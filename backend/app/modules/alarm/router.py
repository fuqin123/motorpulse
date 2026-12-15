"""告警中心接口：列表/详情/认领/闭环/转派/导出。"""
import io
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import current_user, require
from app.core.errors import BadRequest, Forbidden
from app.modules.alarm.models import Alarm, AlarmTimeline
from app.modules.alarm import service as alarm_service
from app.modules.asset.models import Gateway, Motor, Sensor
from app.modules.audit.service import write_audit
from app.modules.auth.models import User

router = APIRouter(prefix="/alarms", tags=["alarms"])


def _can_see(user: User, motor_owner: int | None) -> bool:
    if user.data_scope == "all":
        return True
    return motor_owner == user.id


@router.get("")
async def list_alarms(
    _: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
    status: str | None = None,
    level: str | None = None,
    category: str | None = None,
    rule: str | None = None,
    motor: str | None = None,
    mine: bool = False,
    q: str | None = None,
    sort: str = "triggered_at",
    order: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
):
    stmt = select(Alarm)
    if user_scope_own(_):
        stmt = stmt.where(Alarm.motor_id.in_(select(Motor.id).where(Motor.owner_user_id == _.id)))
    if mine:
        stmt = stmt.where((Alarm.assigned_to == _.id) | (Alarm.acked_by == _.id))
    if status == "open":
        stmt = stmt.where(Alarm.status != "closed")
    elif status:
        stmt = stmt.where(Alarm.status == status)
    if level:
        stmt = stmt.where(Alarm.level == level)
    if category:
        stmt = stmt.where(Alarm.category == category)
    if rule:
        stmt = stmt.where(Alarm.rule_type == rule)
    if motor:
        m = (await db.execute(select(Motor).where(Motor.code == motor))).scalar_one_or_none()
        stmt = stmt.where(Alarm.motor_id == (m.id if m else -1))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(Alarm.title.ilike(like) | Alarm.code.ilike(like) | Alarm.description.ilike(like))

    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    if sort == "level":
        # crit → warn → info，同级按触发时间倒序
        level_order = case((Alarm.level == "crit", 0), (Alarm.level == "warn", 1), else_=2)
        stmt = stmt.order_by(level_order.asc(), Alarm.triggered_at.desc())
    else:
        col = {"triggered_at": Alarm.triggered_at, "level": Alarm.level, "status": Alarm.status, "code": Alarm.code}.get(sort, Alarm.triggered_at)
        stmt = stmt.order_by(col.desc() if order == "desc" else col.asc())
    rows = (await db.execute(stmt.limit(page_size).offset((page - 1) * page_size))).scalars().all()

    motors = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
    users = {u.id: u for u in (await db.execute(select(User))).scalars()}
    sensors = {s.id: s for s in (await db.execute(select(Sensor))).scalars()}
    gateways = {g.id: g for g in (await db.execute(select(Gateway))).scalars()}
    items = [_alarm_row(a, motors, users, sensors, gateways, _.id) for a in rows if _can_see(_, motors.get(a.motor_id).owner_user_id if motors.get(a.motor_id) else None)]
    return {"items": items, "total": total or 0, "page": page, "pageSize": page_size}


def user_scope_own(user: User) -> bool:
    return user.data_scope == "own"


@router.get("/summary")
async def alarm_summary(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    rows = (await db.execute(select(Alarm).where(Alarm.status != "closed"))).scalars().all()
    motors = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
    visible = [a for a in rows if _can_see(_, motors[a.motor_id].owner_user_id if a.motor_id in motors else None)]
    by_level = {"crit": 0, "warn": 0, "info": 0}
    by_status = {"pending": 0, "acknowledged": 0}
    for a in visible:
        by_level[a.level] = by_level.get(a.level, 0) + 1
        if a.status in by_status:
            by_status[a.status] += 1
    return {"open": len(visible), **by_level, **by_status}


@router.get("/closed-recent")
async def closed_recent(days: int = Query(7, ge=1, le=90), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    since = datetime.now(UTC) - timedelta(days=days)
    rows = (await db.execute(
        select(Alarm).where(Alarm.status == "closed", Alarm.closed_at >= since).order_by(Alarm.closed_at.desc()).limit(100)
    )).scalars().all()
    motors = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
    users = {u.id: u for u in (await db.execute(select(User))).scalars()}
    return [
        {
            "code": a.code, "title": a.title, "level": a.level, "ruleType": a.rule_type,
            "motorCode": motors[a.motor_id].code if a.motor_id in motors else None,
            "closedAt": a.closed_at, "closeReason": a.close_reason,
            "closedByName": users[a.closed_by].display_name if a.closed_by in users else ("系统" if not a.closed_by else ""),
            "durationMin": int((a.closed_at - a.triggered_at).total_seconds() / 60) if a.closed_at else None,
        }
        for a in rows
    ]


@router.get("/export")
async def export_alarms(status: str = "open", _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    from app.modules.asset.service import export_rows_xlsx

    stmt = select(Alarm).order_by(Alarm.triggered_at.desc()).limit(5000)
    if status != "all":
        stmt = stmt.where(Alarm.status == status)
    rows = (await db.execute(stmt)).scalars().all()
    motors = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
    users = {u.id: u for u in (await db.execute(select(User))).scalars()}
    data = [["编号", "级别", "类别", "规则", "电机", "标题", "状态", "触发时间", "闭环时间", "闭环方式", "负责人", "处理措施"]]
    for a in rows:
        data.append([
            a.code, a.level, "链路" if a.category == "link" else "电机状态", a.rule_type,
            motors[a.motor_id].code if a.motor_id in motors else "",
            a.title, a.status, str(a.triggered_at), str(a.closed_at or ""), a.close_reason or "",
            users[a.assigned_to].display_name if a.assigned_to in users else "", a.resolution or "",
        ])
    content = export_rows_xlsx(data[0], data[1:])
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=alarms.xlsx"},
    )


@router.get("/{alarm_id}")
async def alarm_detail(alarm_id: int, _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    alarm = await db.get(Alarm, alarm_id)
    if not alarm:
        from app.core.errors import NotFound

        raise NotFound("告警不存在")
    motors = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
    users = {u.id: u for u in (await db.execute(select(User))).scalars()}
    sensors = {s.id: s for s in (await db.execute(select(Sensor))).scalars()}
    gateways = {g.id: g for g in (await db.execute(select(Gateway))).scalars()}
    item = _alarm_row(alarm, motors, users, sensors, gateways, _.id)
    timeline = (await db.execute(
        select(AlarmTimeline).where(AlarmTimeline.alarm_id == alarm.id).order_by(AlarmTimeline.created_at)
    )).scalars().all()
    item["timeline"] = [
        {
            "event": t.event, "at": t.created_at, "actor": users[t.actor_user_id].display_name if t.actor_user_id in users else "系统",
            "detail": t.detail,
        }
        for t in timeline
    ]
    return item


@router.post("/{alarm_id}/ack")
async def ack_alarm(alarm_id: int, user: User = Depends(require("admin", "engineer")), db: AsyncSession = Depends(get_session)):
    alarm = await alarm_service.ack(db, alarm_id, user)
    await write_audit(db, user, "alarm.ack", "alarm", alarm_id)
    await db.commit()
    return {"ok": True, "status": alarm.status}


@router.post("/{alarm_id}/close")
async def close_alarm(alarm_id: int, payload: dict, user: User = Depends(require("admin", "engineer")), db: AsyncSession = Depends(get_session)):
    alarm = await alarm_service.close(db, alarm_id, user, payload.get("resolution", ""))
    await write_audit(db, user, "alarm.close", "alarm", alarm_id, after={"resolution": (payload.get("resolution") or "")[:200]})
    await db.commit()
    return {"ok": True, "status": alarm.status}


@router.post("/{alarm_id}/reassign")
async def reassign_alarm(alarm_id: int, payload: dict, user: User = Depends(require("admin", "engineer")), db: AsyncSession = Depends(get_session)):
    target = payload.get("targetUserId")
    if not target:
        raise BadRequest("缺少 targetUserId")
    alarm = await alarm_service.reassign(db, alarm_id, user, int(target))
    await write_audit(db, user, "alarm.reassign", "alarm", alarm_id, after={"to": target})
    await db.commit()
    return {"ok": True}


def _alarm_row(a: Alarm, motors, users, sensors, gateways, user_id: int) -> dict:
    motor = motors.get(a.motor_id)
    owner = motors.get(a.motor_id)
    owner_name = ""
    owner_id = None
    if motor and motor.owner_user_id in users:
        owner_id = motor.owner_user_id
        owner_name = users[motor.owner_user_id].display_name
    return {
        "id": a.id,
        "code": a.code,
        "category": a.category,
        "ruleType": a.rule_type,
        "level": a.level,
        "status": a.status,
        "title": a.title,
        "description": a.description,
        "advice": a.advice,
        "value": float(a.value) if a.value is not None else None,
        "valueText": a.value_text,
        "limitText": a.limit_text,
        "breachCount": a.breach_count,
        "firstBreachedAt": a.first_breached_at,
        "triggeredAt": a.triggered_at,
        "recoveryAt": a.recovery_at,
        "ackedAt": a.acked_at,
        "ackedByName": users[a.acked_by].display_name if a.acked_by in users else None,
        "closedAt": a.closed_at,
        "closeReason": a.close_reason,
        "resolution": a.resolution,
        "assignedTo": a.assigned_to,
        "assignedToName": users[a.assigned_to].display_name if a.assigned_to in users else None,
        "escalationLevel": a.escalation_level,
        "escalationDueAt": a.escalation_due_at,
        "motorCode": motor.code if motor else None,
        "motorName": motor.name if motor else None,
        "ownerName": owner_name,
        "ownerId": owner_id,
        "sensorCode": sensors[a.sensor_id].code if a.sensor_id in sensors else None,
        "gatewayCode": gateways[a.gateway_id].code if a.gateway_id in gateways else None,
    }
