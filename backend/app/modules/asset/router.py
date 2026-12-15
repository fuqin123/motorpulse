"""台账接口：区域/产线/网关/电机/传感器 CRUD + Excel 导入导出 + 召测。"""
import asyncio

from fastapi import APIRouter, Depends, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import current_user, require
from app.core.errors import BadRequest, Conflict, NotFound
from app.modules.asset import service as asset_service
from app.modules.asset.models import Gateway, Line, Motor, Sensor, Zone
from app.modules.asset.schemas import (
    GatewayIn,
    GatewayOut,
    ImportPreview,
    LineIn,
    LineOut,
    MotorIn,
    MotorOut,
    SensorIn,
    SensorOut,
    ZoneIn,
    ZoneOut,
)
from app.modules.auth.models import User, UserFollow
from app.modules.audit.service import write_audit
from app.modules.collect.models import Command, get_setting
from app.modules.collect.service import enqueue_command

router = APIRouter(tags=["asset"])


# ---------------- 区域 / 产线 ----------------


@router.get("/zones", response_model=list[ZoneOut])
async def list_zones(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return [ZoneOut.model_validate(z) for z in (await db.execute(select(Zone).order_by(Zone.code))).scalars()]


@router.post("/zones", response_model=ZoneOut, status_code=201)
async def create_zone(body: ZoneIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    z = Zone(**body.model_dump())
    db.add(z)
    await write_audit(db, admin, "zone.create", "zone", None, after=body.model_dump())
    await db.commit()
    return ZoneOut.model_validate(z)


@router.put("/zones/{zid}", response_model=ZoneOut)
async def update_zone(zid: int, body: ZoneIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    z = await db.get(Zone, zid)
    if not z:
        raise NotFound("区域不存在")
    await write_audit(db, admin, "zone.update", "zone", zid, before=ZoneOut.model_validate(z).model_dump(), after=body.model_dump())
    for k, v in body.model_dump().items():
        setattr(z, k, v)
    await db.commit()
    return ZoneOut.model_validate(z)


@router.delete("/zones/{zid}", status_code=204)
async def delete_zone(zid: int, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    z = await db.get(Zone, zid)
    if not z:
        raise NotFound("区域不存在")
    n = await db.scalar(select(func.count()).select_from(Motor).where(Motor.zone_id == zid))
    if n:
        raise Conflict(f"该区域下还有 {n} 台电机，不能删除")
    await db.delete(z)
    await write_audit(db, admin, "zone.delete", "zone", zid)
    await db.commit()
    return None


@router.get("/lines", response_model=list[LineOut])
async def list_lines(zone: str | None = None, _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    q = select(Line).order_by(Line.code)
    if zone:
        z = (await db.execute(select(Zone).where(Zone.code == zone))).scalar_one_or_none()
        if z:
            q = q.where(Line.zone_id == z.id)
    return [LineOut.model_validate(l) for l in (await db.execute(q)).scalars()]


@router.post("/lines", response_model=LineOut, status_code=201)
async def create_line(body: LineIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if not await db.get(Zone, body.zone_id):
        raise NotFound("区域不存在")
    l = Line(**body.model_dump())
    db.add(l)
    await write_audit(db, admin, "line.create", "line", None, after=body.model_dump())
    await db.commit()
    return LineOut.model_validate(l)


@router.put("/lines/{lid}", response_model=LineOut)
async def update_line(lid: int, body: LineIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    l = await db.get(Line, lid)
    if not l:
        raise NotFound("产线不存在")
    for k, v in body.model_dump().items():
        setattr(l, k, v)
    await write_audit(db, admin, "line.update", "line", lid, after=body.model_dump())
    await db.commit()
    return LineOut.model_validate(l)


@router.delete("/lines/{lid}", status_code=204)
async def delete_line(lid: int, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    l = await db.get(Line, lid)
    if not l:
        raise NotFound("产线不存在")
    n = await db.scalar(select(func.count()).select_from(Motor).where(Motor.line_id == lid))
    if n:
        raise Conflict(f"该产线下还有 {n} 台电机，不能删除")
    await db.delete(l)
    await write_audit(db, admin, "line.delete", "line", lid)
    await db.commit()
    return None


# ---------------- 网关 ----------------


@router.get("/gateways", response_model=list[GatewayOut])
async def list_gateways(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return [GatewayOut.model_validate(g) for g in (await db.execute(select(Gateway).order_by(Gateway.code))).scalars()]


@router.post("/gateways", response_model=GatewayOut, status_code=201)
async def create_gateway(body: GatewayIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if body.framer not in ("rtu", "tcp"):
        raise BadRequest("帧格式必须是 rtu/tcp")
    g = Gateway(**body.model_dump())
    db.add(g)
    await write_audit(db, admin, "gateway.create", "gateway", None, after=body.model_dump())
    await db.commit()
    return GatewayOut.model_validate(g)


@router.put("/gateways/{gid}", response_model=GatewayOut)
async def update_gateway(gid: int, body: GatewayIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    g = await db.get(Gateway, gid)
    if not g:
        raise NotFound("网关不存在")
    await write_audit(db, admin, "gateway.update", "gateway", gid, before=GatewayOut.model_validate(g).model_dump(), after=body.model_dump())
    for k, v in body.model_dump().items():
        setattr(g, k, v)
    await db.commit()
    return GatewayOut.model_validate(g)


@router.delete("/gateways/{gid}", status_code=204)
async def delete_gateway(gid: int, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    g = await db.get(Gateway, gid)
    if not g:
        raise NotFound("网关不存在")
    n = await db.scalar(select(func.count()).select_from(Sensor).where(Sensor.gateway_id == gid))
    if n:
        raise Conflict(f"该网关下还挂着 {n} 个传感器点位，不能删除")
    await db.delete(g)
    await write_audit(db, admin, "gateway.delete", "gateway", gid)
    await db.commit()
    return None


@router.post("/gateways/{gid}/poll")
async def poll_gateway(gid: int, admin: User = Depends(require("admin", "engineer")), db: AsyncSession = Depends(get_session)):
    g = await db.get(Gateway, gid)
    if not g:
        raise NotFound("网关不存在")
    cid = await enqueue_command(db, "poll_gateway", gid, requested_by=admin.username)
    await db.commit()
    result = await _await_command(db, cid)
    return {"commandId": cid, **(result or {})}


# ---------------- 电机 ----------------


@router.get("/motors")
async def list_motors(
    _: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
    q: str | None = None,
    zone: str | None = None,
    line: str | None = None,
    status: str | None = None,
    power: str | None = None,
    owner: str | None = None,
    mine: bool = False,
    sort: str = "code",
    order: str = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
):
    """台账列表：筛选 + 排序 + 分页，与 motor_latest 联表。"""
    from app.modules.series.models import MotorLatest

    user = _
    stmt = select(Motor, MotorLatest).outerjoin(MotorLatest, MotorLatest.motor_id == Motor.id)

    # 数据范围：own 只能看自己负责的电机
    if user.data_scope == "own":
        stmt = stmt.where(Motor.owner_user_id == user.id)
    elif mine and owner == "me":
        stmt = stmt.where(Motor.owner_user_id == user.id)
    elif owner:
        u = (await db.execute(select(User).where(User.username == owner))).scalar_one_or_none()
        if u:
            stmt = stmt.where(Motor.owner_user_id == u.id)

    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(Motor.code.ilike(like) | Motor.name.ilike(like) | Motor.location.ilike(like))
    if zone:
        z = (await db.execute(select(Zone).where(Zone.code == zone))).scalar_one_or_none()
        stmt = stmt.where(Motor.zone_id == (z.id if z else -1))
    if line:
        l = (await db.execute(select(Line).where(Line.code == line))).scalar_one_or_none()
        stmt = stmt.where(Motor.line_id == (l.id if l else -1))
    if status:
        stmt = stmt.where(MotorLatest.status == status)
    if power:
        stmt = stmt.where(Motor.power_class == power.upper())
    stmt = stmt.where(Motor.enabled.is_(True))

    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    col_map = {
        "code": Motor.code, "name": Motor.name, "temp": MotorLatest.temp, "load": MotorLatest.load_pct,
        "vib": MotorLatest.vib_total, "avg_current": MotorLatest.avg_current, "imb": MotorLatest.imbalance_pct,
        "status": MotorLatest.status, "slot": MotorLatest.slot_at,
    }
    col = col_map.get(sort, Motor.code)
    stmt = stmt.order_by(col.desc() if order == "desc" else col.asc()).limit(page_size).offset((page - 1) * page_size)
    rows = (await db.execute(stmt)).all()
    items = []
    zones, lines = await asset_service.zone_line_maps(db)
    users = {u.id: u for u in (await db.execute(select(User))).scalars()}
    for m, latest in rows:
        item = MotorOut.model_validate(m)
        item_row = item.model_dump(by_alias=True)
        item_row.update(
            zoneCode=zones[m.zone_id].code if m.zone_id in zones else "",
            zoneName=zones[m.zone_id].name if m.zone_id in zones else "",
            zoneColor=zones[m.zone_id].color if m.zone_id in zones else "",
            lineCode=lines[m.line_id].code if m.line_id in lines else "",
            lineName=lines[m.line_id].name if m.line_id in lines else "",
            ownerName=users[m.owner_user_id].display_name if m.owner_user_id in users else "",
            temp=float(latest.temp) if latest and latest.temp is not None else None,
            currentA=float(latest.current_a) if latest and latest.current_a is not None else None,
            currentB=float(latest.current_b) if latest and latest.current_b is not None else None,
            currentC=float(latest.current_c) if latest and latest.current_c is not None else None,
            avgCurrent=float(latest.avg_current) if latest and latest.avg_current is not None else None,
            loadPct=round(float(latest.load_pct), 1) if latest and latest.load_pct is not None else None,
            imbalancePct=round(float(latest.imbalance_pct), 1) if latest and latest.imbalance_pct is not None else None,
            vibX=float(latest.vib_x) if latest and latest.vib_x is not None else None,
            vibY=float(latest.vib_y) if latest and latest.vib_y is not None else None,
            vibZ=float(latest.vib_z) if latest and latest.vib_z is not None else None,
            vibTotal=float(latest.vib_total) if latest and latest.vib_total is not None else None,
            operatingState=latest.operating_state if latest else None,
            status=latest.status if latest else "off",
            quality=latest.quality if latest else 0,
            slotAt=latest.slot_at if latest else None,
        )
        items.append(item_row)
    return {"items": items, "total": total or 0, "page": page, "pageSize": page_size}


@router.get("/motors/export")
async def export_motors(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    data = await asset_service.export_motors_xlsx(db)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=motors.xlsx"},
    )


@router.get("/motors/{code}")
async def motor_detail(code: str, _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    from app.modules.series.models import MotorLatest

    m = await asset_service.get_motor_by_code(db, code)
    latest = await db.get(MotorLatest, m.id)
    zones, lines = await asset_service.zone_line_maps(db)
    owner = await db.get(User, m.owner_user_id) if m.owner_user_id else None
    sensors = (await db.execute(select(Sensor).where(Sensor.motor_id == m.id).order_by(Sensor.kind))).scalars().all()
    followed = bool(
        await db.scalar(select(func.count()).select_from(UserFollow).where(UserFollow.user_id == _.id, UserFollow.motor_id == m.id))
    )
    item = MotorOut.model_validate(m).model_dump(by_alias=True)
    item.update(
        zoneCode=zones[m.zone_id].code if m.zone_id in zones else "",
        zoneName=zones[m.zone_id].name if m.zone_id in zones else "",
        zoneColor=zones[m.zone_id].color if m.zone_id in zones else "",
        lineCode=lines[m.line_id].code if m.line_id in lines else "",
        lineName=lines[m.line_id].name if m.line_id in lines else "",
        ownerName=owner.display_name if owner else "",
        followed=followed,
        sensors=[SensorOut.model_validate(s).model_dump(by_alias=True) for s in sensors],
        latest={
            "temp": float(latest.temp) if latest and latest.temp is not None else None,
            "currentA": float(latest.current_a) if latest and latest.current_a is not None else None,
            "currentB": float(latest.current_b) if latest and latest.current_b is not None else None,
            "currentC": float(latest.current_c) if latest and latest.current_c is not None else None,
            "avgCurrent": float(latest.avg_current) if latest and latest.avg_current is not None else None,
            "loadPct": round(float(latest.load_pct), 1) if latest and latest.load_pct is not None else None,
            "imbalancePct": round(float(latest.imbalance_pct), 1) if latest and latest.imbalance_pct is not None else None,
            "vibX": float(latest.vib_x) if latest and latest.vib_x is not None else None,
            "vibY": float(latest.vib_y) if latest and latest.vib_y is not None else None,
            "vibZ": float(latest.vib_z) if latest and latest.vib_z is not None else None,
            "vibTotal": float(latest.vib_total) if latest and latest.vib_total is not None else None,
            "operatingState": latest.operating_state if latest else None,
            "status": latest.status if latest else "off",
            "quality": latest.quality if latest else 0,
            "slotAt": latest.slot_at if latest else None,
        },
    )
    return item


@router.put("/motors/{code}", response_model=MotorOut)
async def update_motor(code: str, body: MotorIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    m = await asset_service.get_motor_by_code(db, code)
    await write_audit(db, admin, "motor.update", "motor", m.id, before=MotorOut.model_validate(m).model_dump(by_alias=True), after=body.model_dump())
    for k, v in body.model_dump(exclude={"code"}).items():
        setattr(m, k, v)
    await db.commit()
    return MotorOut.model_validate(m)


@router.post("/motors/{code}/poll")
async def poll_motor(code: str, user: User = Depends(require("admin", "engineer")), db: AsyncSession = Depends(get_session)):
    m = await asset_service.get_motor_by_code(db, code)
    cid = await enqueue_command(db, "poll_motor", m.id, requested_by=user.username)
    await db.commit()
    result = await _await_command(db, cid)
    return {"commandId": cid, **(result or {})}


@router.get("/motors/{code}/siblings")
async def motor_siblings(code: str, _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    """同产线电机对比（含排名）。"""
    from app.modules.series.models import MotorLatest

    m = await asset_service.get_motor_by_code(db, code)
    rows = (await db.execute(
        select(Motor, MotorLatest)
        .outerjoin(MotorLatest, MotorLatest.motor_id == Motor.id)
        .where(Motor.line_id == m.line_id, Motor.enabled.is_(True))
        .order_by(Motor.code)
    )).all()
    items = []
    for mo, latest in rows:
        if not latest or latest.temp is None:
            continue
        items.append({
            "code": mo.code, "name": mo.name, "powerClass": mo.power_class,
            "temp": float(latest.temp), "loadPct": round(float(latest.load_pct), 1) if latest.load_pct is not None else None,
            "vibTotal": float(latest.vib_total) if latest.vib_total is not None else None,
            "status": latest.status,
        })
    items.sort(key=lambda x: x["temp"], reverse=True)
    for i, it in enumerate(items, 1):
        it["rank"] = i
    return {"lineCode": m.code, "items": items}


@router.post("/motors/import/preview")
async def import_motors_preview(file: UploadFile, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise BadRequest("只接受 .xlsx 文件")
    content = await file.read()
    parsed = await asset_service.parse_motors_xlsx(db, content)
    preview = ImportPreview(
        kind="motors", total_rows=parsed["total_rows"], to_create=len(parsed["to_create"]), to_update=len(parsed["to_update"]),
        errors=parsed["errors"], sample=parsed["sample"],
    )
    return {"preview": preview.model_dump(), "payload": {"motors": parsed}}


@router.post("/motors/import/confirm")
async def import_motors_confirm(payload: dict, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    """payload: {motors: {to_create:[...], to_update:[...]}} — 预览回传，单事务写入。"""
    parsed = payload.get("motors")
    if not parsed:
        raise BadRequest("缺少预览数据")
    created, updated = await asset_service.apply_motors_import(db, parsed)
    await write_audit(db, admin, "motor.import", "motor", None, after={"created": created, "updated": updated})
    await db.commit()
    return {"created": created, "updated": updated}


@router.post("/sensors/import/preview")
async def import_sensors_preview(file: UploadFile, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise BadRequest("只接受 .xlsx 文件")
    content = await file.read()
    parsed = await asset_service.parse_sensors_xlsx(db, content)
    preview = ImportPreview(
        kind="sensors", total_rows=parsed["total_rows"], to_create=len(parsed["to_create"]), to_update=len(parsed["to_update"]),
        errors=parsed["errors"], sample=parsed["sample"],
    )
    return {"preview": preview.model_dump(), "payload": {"sensors": parsed}}


@router.post("/sensors/import/confirm")
async def import_sensors_confirm(payload: dict, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    parsed = payload.get("sensors")
    if not parsed:
        raise BadRequest("缺少预览数据")
    created, updated = await asset_service.apply_sensors_import(db, parsed)
    await write_audit(db, admin, "sensor.import", "sensor", None, after={"created": created, "updated": updated})
    await db.commit()
    return {"created": created, "updated": updated}


@router.post("/gateways/import/preview")
async def import_gateways_preview(file: UploadFile, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise BadRequest("只接受 .xlsx 文件")
    content = await file.read()
    parsed = await asset_service.parse_gateways_xlsx(db, content)
    preview = ImportPreview(
        kind="gateways", total_rows=parsed["total_rows"], to_create=len(parsed["to_create"]), to_update=len(parsed["to_update"]),
        errors=parsed["errors"], sample=[],
    )
    return {"preview": preview.model_dump(), "payload": {"gateways": parsed}}


@router.post("/gateways/import/confirm")
async def import_gateways_confirm(payload: dict, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    parsed = payload.get("gateways")
    if not parsed:
        raise BadRequest("缺少预览数据")
    created, updated = await asset_service.apply_gateways_import(db, parsed)
    await write_audit(db, admin, "gateway.import", "gateway", None, after={"created": created, "updated": updated})
    await db.commit()
    return {"created": created, "updated": updated}


@router.get("/import/template")
async def import_template(_: User = Depends(require("admin"))):
    data = asset_service.build_template_xlsx()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=import-template.xlsx"},
    )


# ---------------- 传感器 ----------------


@router.get("/sensors", response_model=list[SensorOut])
async def list_sensors(motor: str | None = None, _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    q = select(Sensor)
    if motor:
        m = await asset_service.get_motor_by_code(db, motor)
        q = q.where(Sensor.motor_id == m.id)
    return [SensorOut.model_validate(s) for s in (await db.execute(q.order_by(Sensor.code))).scalars()]


@router.post("/sensors", response_model=SensorOut, status_code=201)
async def create_sensor(body: SensorIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    data = body.model_dump()
    if body.motor_id is None and body.motor_code:
        m = await asset_service.get_motor_by_code(db, body.motor_code)
        data["motor_id"] = m.id
    if body.gateway_id is None and body.gateway_code:
        g = (await db.execute(select(Gateway).where(Gateway.code == body.gateway_code))).scalar_one_or_none()
        if not g:
            raise NotFound("网关不存在")
        data["gateway_id"] = g.id
    if data.get("motor_id") is None or data.get("gateway_id") is None:
        raise BadRequest("必须提供电机与网关")
    if body.kind not in ("temperature", "current", "vibration"):
        raise BadRequest("kind 不合法")
    if not (1 <= body.slave_id <= 247 and 0 <= body.register_address <= 65535 and 1 <= body.register_count <= 16):
        raise BadRequest("从站/寄存器参数越界")
    for k in ("motor_code", "gateway_code"):
        data.pop(k, None)
    s = Sensor(**data)
    db.add(s)
    await write_audit(db, admin, "sensor.create", "sensor", None, after=data)
    await db.commit()
    return SensorOut.model_validate(s)


@router.put("/sensors/{sid}", response_model=SensorOut)
async def update_sensor(sid: int, body: SensorIn, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    s = await db.get(Sensor, sid)
    if not s:
        raise NotFound("传感器不存在")
    data = body.model_dump(exclude={"motor_code", "gateway_code"})
    await write_audit(db, admin, "sensor.update", "sensor", sid, after=data)
    for k, v in data.items():
        if k in ("motor_id", "gateway_id") and v is None:
            continue
        setattr(s, k, v)
    await db.commit()
    return SensorOut.model_validate(s)


@router.post("/sensors/{sid}/poll")
async def poll_sensor(sid: int, user: User = Depends(require("admin", "engineer")), db: AsyncSession = Depends(get_session)):
    s = await db.get(Sensor, sid)
    if not s:
        raise NotFound("传感器不存在")
    cid = await enqueue_command(db, "poll_sensor", sid, requested_by=user.username)
    await db.commit()
    result = await _await_command(db, cid)
    return {"commandId": cid, **(result or {})}


# ---------------- 关注 ----------------


@router.post("/motors/{code}/follow", status_code=201)
async def follow_motor(code: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    m = await asset_service.get_motor_by_code(db, code)
    exists = await db.scalar(select(func.count()).select_from(UserFollow).where(UserFollow.user_id == user.id, UserFollow.motor_id == m.id))
    if not exists:
        db.add(UserFollow(user_id=user.id, motor_id=m.id))
        await db.commit()
    return {"ok": True}


@router.delete("/motors/{code}/follow", status_code=204)
async def unfollow_motor(code: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    m = await asset_service.get_motor_by_code(db, code)
    row = (await db.execute(select(UserFollow).where(UserFollow.user_id == user.id, UserFollow.motor_id == m.id))).scalar_one_or_none()
    if row:
        await db.delete(row)
        await db.commit()
    return None


async def _await_command(db: AsyncSession, cid: int, timeout: float = 20.0) -> dict | None:
    """等 collector 执行完召测命令（命令由 collector 进程处理）。"""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        await db.commit()  # 结束事务，开新快照
        db.expire_all()  # 命令对象已在身份映射里，必须过期后重查，否则永远读到 queued
        cmd = await db.get(Command, cid)
        if cmd and cmd.status in ("done", "failed"):
            return {"status": cmd.status, "result": cmd.result}
        await asyncio.sleep(0.8)
    db.expire_all()
    cmd = await db.get(Command, cid)
    return {"status": cmd.status if cmd else "queued", "result": cmd.result if cmd else None, "timeout": True}
