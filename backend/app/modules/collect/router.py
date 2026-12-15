"""采集健康与设置接口。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import current_user, require
from app.core.errors import BadRequest, NotFound
from app.modules.asset.models import Gateway, Motor, Sensor
from app.modules.auth.models import User
from app.modules.collect.models import Command, ReadFailure, Retry, SensorStatus, Setting, get_setting, save_setting
from app.modules.collect.schemas import (
    CollectSettings,
    CollectorStatusOut,
    CommandOut,
    CycleOut,
    GatewayStateOut,
    ReadFailureOut,
    RetryOut,
    SensorHealthOut,
)
from app.modules.collect import service as collect_service
from app.modules.audit.service import write_audit

router = APIRouter(tags=["collection"])


@router.get("/collection/sli")
async def get_sli(hours: int = Query(24, ge=1, le=168), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await collect_service.compute_sli(db, hours)


@router.get("/collection/cycles", response_model=list[CycleOut])
async def list_cycles(limit: int = Query(30, ge=1, le=200), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return [CycleOut.model_validate(c) for c in await collect_service.recent_cycles(db, limit)]


@router.get("/collection/gateways", response_model=list[GatewayStateOut])
async def gateway_states(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return [GatewayStateOut.model_validate(g) for g in await collect_service.gateway_breaker_states(db)]


@router.get("/collection/retries", response_model=list[RetryOut])
async def list_retries(limit: int = Query(50, ge=1, le=200), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    rows = await collect_service.recent_retries(db, limit)
    sensor_ids = {r.sensor_id for r in rows}
    sensors = {}
    if sensor_ids:
        srows = await db.execute(select(Sensor, Motor).join(Motor, Motor.id == Sensor.motor_id).where(Sensor.id.in_(sensor_ids)))
        sensors = {s.id: (s, m) for s, m in srows}
    out = []
    for r in rows:
        item = RetryOut.model_validate(r)
        if r.sensor_id in sensors:
            s, m = sensors[r.sensor_id]
            item.sensor_code = s.code
            item.motor_code = m.code
        out.append(item)
    return out


@router.get("/collection/sensor-health", response_model=list[SensorHealthOut])
async def sensor_health(limit: int = Query(50, ge=1, le=200), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    rows = await collect_service.sensor_health_top(db, limit)
    srows = await db.execute(
        select(Sensor, Motor, Gateway).join(Motor, Motor.id == Sensor.motor_id).join(Gateway, Gateway.id == Sensor.gateway_id).where(Sensor.id.in_([s.sensor_id for s in rows]))
    )
    meta = {s.id: (s, m, g) for s, m, g in srows}
    out = []
    for st in rows:
        item = SensorHealthOut.model_validate(st)
        meta_row = meta.get(st.sensor_id)
        if meta_row:
            s, m, g = meta_row
            item.sensor_code, item.motor_code, item.gateway_code = s.code, m.code, g.code
        out.append(item)
    return out


@router.get("/collection/chain")
async def chain_status(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    """链路总览：collector 心跳 + 各网关状态 + 各传感器状态计数。"""
    hb = await collect_service.get_heartbeats(db)
    gateways = await collect_service.gateway_breaker_states(db)
    counts = {"ok": 0, "degraded": 0, "down": 0}
    rows = await db.execute(select(SensorStatus.status, SensorStatus.sensor_id))
    sensor_meta = (await db.execute(select(Sensor.gateway_id))).scalars().all()
    n_sensors = len(sensor_meta)
    for status, _sid in rows:
        counts[status] = counts.get(status, 0) + 1
    gw_open = sum(1 for g in gateways if g["breakerOpen"])
    return {
        **hb,
        "gateways": [GatewayStateOut.model_validate(g) for g in gateways],
        "gatewayTotal": len(gateways),
        "gatewayBreakerOpen": gw_open,
        "sensorTotal": n_sensors,
        "sensorCounts": counts,
    }


@router.get("/collection/read-failures", response_model=list[ReadFailureOut])
async def read_failures(limit: int = Query(100, ge=1, le=500), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    rows = await collect_service.recent_read_failures(db, limit)
    sensor_ids = {r.sensor_id for r in rows}
    sensors = {}
    if sensor_ids:
        srows = await db.execute(select(Sensor, Motor).join(Motor, Motor.id == Sensor.motor_id).where(Sensor.id.in_(sensor_ids)))
        sensors = {s.id: (s, m) for s, m in srows}
    out = []
    for r in rows:
        item = ReadFailureOut.model_validate(r)
        if r.sensor_id in sensors:
            s, m = sensors[r.sensor_id]
            item.sensor_code, item.motor_code = s.code, m.code
        out.append(item)
    return out


@router.get("/collection/commands", response_model=list[CommandOut])
async def list_commands(limit: int = Query(50, ge=1, le=200), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    rows = (await db.execute(select(Command).order_by(Command.created_at.desc()).limit(limit))).scalars().all()
    return [CommandOut.model_validate(c) for c in rows]


# ---------------- 设置 ----------------


@router.get("/settings/collect", response_model=CollectSettings)
async def get_collect_settings(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return CollectSettings(**await get_setting(db, "collect", CollectSettings().model_dump()))


@router.put("/settings/collect", response_model=CollectSettings)
async def put_collect_settings(body: CollectSettings, version: int | None = None, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if not (1 <= body.period_min <= 120):
        raise BadRequest("周期必须在 1-120 分钟")
    data = body.model_dump()
    await save_setting(db, "collect", data, updated_by=admin.username, expect_version=version)
    await write_audit(db, admin, "settings.collect_update", "settings", None, after=data)
    await db.commit()
    return body


@router.get("/settings/notify")
async def get_notify_settings(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    from app.modules.notify.service import DEFAULT_NOTIFY

    return await get_setting(db, "notify", DEFAULT_NOTIFY)


@router.put("/settings/notify")
async def put_notify_settings(body: dict, version: int | None = None, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    from app.modules.notify.service import validate_notify_settings

    data = validate_notify_settings(body)
    await save_setting(db, "notify", data, updated_by=admin.username, expect_version=version)
    await write_audit(db, admin, "settings.notify_update", "settings", None, after=data)
    await db.commit()
    return data


@router.post("/notify/test")
async def test_notify_channel(admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    from app.modules.notify.service import send_test_group

    ok, detail = await send_test_group(db)
    await db.commit()
    return {"ok": ok, "detail": detail}
