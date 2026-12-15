"""策略模板接口：CRUD + 影响预览（含继承链生效模板查询）。"""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import current_user, require
from app.core.errors import BadRequest, Conflict, NotFound
from app.modules.alarm.models import PolicyTemplate
from app.modules.alarm.service import resolve_policy
from app.modules.asset.models import Line, Motor, Zone
from app.modules.asset.service import get_motor_by_code
from app.modules.audit.service import write_audit
from app.modules.auth.models import User

router = APIRouter(prefix="/policies", tags=["policy"])


def _template_out(t: PolicyTemplate) -> dict:
    return {
        "id": t.id, "name": t.name, "isDefault": t.is_default, "version": t.version,
        "tempLimit": t.temp_limit, "tempWarnMargin": t.temp_warn_margin, "tempRiseLimit": t.temp_rise_limit,
        "currentBaseFactor": t.current_base_factor, "overloadDeviationPct": t.overload_deviation_pct,
        "imbalanceLimitPct": t.imbalance_limit_pct, "vibLimit": t.vib_limit, "vibWarnRatio": t.vib_warn_ratio,
        "confirmCount": t.confirm_count, "tempDeviationPct": t.temp_deviation_pct,
        "currentDeviationPct": t.current_deviation_pct, "vibrationDeviationPct": t.vibration_deviation_pct,
        "baselineDays": t.baseline_days, "offlineCycles": t.offline_cycles,
    }


@router.get("")
async def list_policies(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    rows = (await db.execute(select(PolicyTemplate).order_by(PolicyTemplate.is_default.desc(), PolicyTemplate.id))).scalars().all()
    counts = dict((await db.execute(
        select(Motor.policy_template_id, func.count()).group_by(Motor.policy_template_id)
    )).all())
    return [
        {**_template_out(t), "motorCount": int(counts.get(t.id, 0))}
        for t in rows
    ]


@router.post("", status_code=201)
async def create_policy(payload: dict, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise BadRequest("模板名称不能为空")
    exists = (await db.execute(select(PolicyTemplate).where(PolicyTemplate.name == name))).scalar_one_or_none()
    if exists:
        raise Conflict("同名模板已存在")
    t = PolicyTemplate(name=name, **_filter_fields(payload))
    db.add(t)
    await write_audit(db, admin, "policy.create", "policy_template", None, after=_template_out(t))
    await db.commit()
    return _template_out(t)


@router.put("/{pid}")
async def update_policy(pid: int, payload: dict, version: int | None = None, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    t = await db.get(PolicyTemplate, pid)
    if not t:
        raise NotFound("模板不存在")
    if version is not None and version != t.version:
        raise Conflict("模板已被他人修改，请刷新后重试")
    before = _template_out(t)
    for k, v in _filter_fields(payload).items():
        setattr(t, k, v)
    t.version += 1
    affected = await affected_motors(db, pid)
    await write_audit(
        db, admin, "policy.update", "policy_template", pid,
        before=before, after=_template_out(t), affected_count=len(affected),
    )
    await db.commit()
    return {**_template_out(t), "affectedMotors": affected}


@router.delete("/{pid}", status_code=204)
async def delete_policy(pid: int, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    t = await db.get(PolicyTemplate, pid)
    if not t:
        raise NotFound("模板不存在")
    if t.is_default:
        raise BadRequest("默认模板不能删除")
    affected = await affected_motors(db, pid)
    if affected:
        raise Conflict(f"仍有 {len(affected)} 台电机引用该模板，请先解除引用")
    await db.delete(t)
    await write_audit(db, admin, "policy.delete", "policy_template", pid)
    await db.commit()
    return None


@router.post("/preview")
async def preview_policy(payload: dict, _: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    """变更影响预览：返回引用该模板的电机清单。"""
    pid = payload.get("id")
    if pid is None:
        return {"count": 0, "motors": []}
    motors = await affected_motors(db, int(pid))
    return {"count": len(motors), "motors": motors}


@router.get("/motors/{code}")
async def motor_policy(code: str, _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    """查看单机生效策略（解析继承链 + 覆盖）。"""
    motor = await get_motor_by_code(db, code)
    line = await db.get(Line, motor.line_id)
    zone = await db.get(Zone, motor.zone_id)
    effective = await resolve_policy(db, motor)
    template = None
    if motor.policy_template_id:
        t = await db.get(PolicyTemplate, motor.policy_template_id)
        template = {"id": t.id, "name": t.name} if t else None
    return {
        "motorCode": motor.code,
        "template": template,
        "source": "motor" if motor.policy_template_id else ("line" if line and line.policy_template_id else ("zone" if zone and zone.policy_template_id else "default")),
        "override": motor.policy_override or {},
        "effective": {
            "tempLimit": effective.temp_limit, "tempWarnMargin": effective.temp_warn_margin,
            "tempRiseLimit": effective.temp_rise_limit, "currentBaseFactor": effective.current_base_factor,
            "overloadDeviationPct": effective.overload_deviation_pct, "imbalanceLimitPct": effective.imbalance_limit_pct,
            "vibLimit": effective.vib_limit, "vibWarnRatio": effective.vib_warn_ratio,
            "confirmCount": effective.confirm_count, "tempDeviationPct": effective.temp_deviation_pct,
            "currentDeviationPct": effective.current_deviation_pct, "vibrationDeviationPct": effective.vibration_deviation_pct,
            "baselineDays": effective.baseline_days, "offlineCycles": effective.offline_cycles,
        },
    }


@router.put("/motors/{code}")
async def set_motor_policy(code: str, payload: dict, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    """单机策略：指定模板 + 覆盖字段。"""
    motor = await get_motor_by_code(db, code)
    template_id = payload.get("templateId")
    if template_id is not None:
        t = await db.get(PolicyTemplate, int(template_id))
        if not t:
            raise NotFound("模板不存在")
    motor.policy_template_id = int(template_id) if template_id is not None else None
    motor.policy_override = payload.get("override") or {}
    await write_audit(db, admin, "policy.motor_update", "motor", motor.id,
                      after={"templateId": motor.policy_template_id, "override": motor.policy_override})
    await db.commit()
    return {"ok": True}


async def affected_motors(db: AsyncSession, template_id: int) -> list[str]:
    rows = (await db.execute(select(Motor).where(Motor.policy_template_id == template_id).order_by(Motor.code))).scalars().all()
    # 产线/区域引用也算影响
    line_ids = {l.id for l in (await db.execute(select(Line).where(Line.policy_template_id == template_id))).scalars()}
    zone_ids = {z.id for z in (await db.execute(select(Zone).where(Zone.policy_template_id == template_id))).scalars()}
    inherited = (await db.execute(
        select(Motor).where(Motor.policy_template_id.is_(None), Motor.line_id.in_(line_ids) | Motor.zone_id.in_(zone_ids))
    )).scalars().all()
    return sorted({m.code for m in rows} | {m.code for m in inherited})


FIELD_MAP = {
    "tempLimit": "temp_limit", "tempWarnMargin": "temp_warn_margin", "tempRiseLimit": "temp_rise_limit",
    "currentBaseFactor": "current_base_factor", "overloadDeviationPct": "overload_deviation_pct",
    "imbalanceLimitPct": "imbalance_limit_pct", "vibLimit": "vib_limit", "vibWarnRatio": "vib_warn_ratio",
    "confirmCount": "confirm_count", "tempDeviationPct": "temp_deviation_pct",
    "currentDeviationPct": "current_deviation_pct", "vibrationDeviationPct": "vibration_deviation_pct",
    "baselineDays": "baseline_days", "offlineCycles": "offline_cycles", "isDefault": "is_default",
}


def _filter_fields(payload: dict) -> dict:
    out = {}
    for camel, snake in FIELD_MAP.items():
        if camel in payload and payload[camel] is not None:
            out[snake] = payload[camel]
    return out
