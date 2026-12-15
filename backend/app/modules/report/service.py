"""总览与对比分析聚合查询（只读多表）。"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.alarm.models import Alarm
from app.modules.asset.models import Gateway, Line, Motor, Sensor, Zone
from app.modules.auth.models import User
from app.modules.collect.service import get_heartbeats
from app.modules.series.models import MotorLatest, SampleHourly


async def overview(db: AsyncSession, user) -> dict:
    """总览 KPI + 区域健康 + 优先告警。"""
    motors = (await db.execute(select(Motor).where(Motor.enabled.is_(True)))).scalars().all()
    latest = {l.motor_id: l for l in (await db.execute(select(MotorLatest))).scalars()}
    zones = (await db.execute(select(Zone).order_by(Zone.code))).scalars().all()
    lines = (await db.execute(select(Line))).scalars().all()
    users = {u.id: u for u in (await db.execute(select(User))).scalars()}

    # 数据范围
    if user.data_scope == "own":
        motors = [m for m in motors if m.owner_user_id == user.id]

    counts = {"ok": 0, "warn": 0, "crit": 0, "off": 0}
    temps, loads = [], []
    for m in motors:
        l = latest.get(m.id)
        st = l.status if l else "off"
        counts[st] = counts.get(st, 0) + 1
        if l and l.temp is not None:
            temps.append(float(l.temp))
        if l and l.load_pct is not None:
            loads.append(float(l.load_pct))

    zone_health = []
    for z in zones:
        zm = [m for m in motors if m.zone_id == z.id]
        if not zm:
            continue
        zc = {"ok": 0, "warn": 0, "crit": 0, "off": 0}
        zt = [float(latest[m.id].temp) for m in zm if m.id in latest and latest[m.id].temp is not None]
        zl = [float(latest[m.id].load_pct) for m in zm if m.id in latest and latest[m.id].load_pct is not None]
        for m in zm:
            l = latest.get(m.id)
            zc[l.status if l else "off"] += 1
        zone_health.append({
            "code": z.code, "name": z.name, "color": z.color, "count": len(zm), **zc,
            "avgTemp": round(sum(zt) / len(zt), 1) if zt else None,
            "avgLoad": round(sum(zl) / len(zl), 1) if zl else None,
            "lines": [
                {
                    "code": ln.code, "name": ln.name, "count": sum(1 for m in zm if m.line_id == ln.id),
                    "avgTemp": _avg([float(latest[m.id].temp) for m in zm if m.line_id == ln.id and m.id in latest and latest[m.id].temp is not None]),
                    "avgLoad": _avg([float(latest[m.id].load_pct) for m in zm if m.line_id == ln.id and m.id in latest and latest[m.id].load_pct is not None]),
                    "statusCounts": _status_counts(zm, latest, ln.id),
                }
                for ln in lines if ln.zone_id == z.id
            ],
        })

    # 优先告警（crit 优先 → 触发时间倒序）
    alarm_rows = (await db.execute(
        select(Alarm).where(Alarm.status != "closed").order_by(Alarm.triggered_at.desc()).limit(200)
    )).scalars().all()
    motor_map = {m.id: m for m in motors}
    priority = []
    for a in alarm_rows:
        if a.motor_id and a.motor_id in motor_map or a.motor_id is None:
            motor = motor_map.get(a.motor_id) if a.motor_id else None
            priority.append({
                "id": a.id, "code": a.code, "level": a.level, "title": a.title, "ruleType": a.rule_type,
                "motorCode": motor.code if motor else None,
                "motorName": motor.name if motor else (a.description[:40]),
                "ownerName": users[motor.owner_user_id].display_name if motor and motor.owner_user_id in users else "",
                "triggeredAt": a.triggered_at, "status": a.status,
            })
        if len(priority) >= 6:
            break

    hb = await get_heartbeats(db)
    last_cycle = (await db.execute(
        select(func.max(MotorLatest.slot_at))
    )).scalar()
    return {
        "kpi": {
            "total": len(motors), "online": counts["ok"] + counts["warn"] + counts["crit"],
            **counts,
            "avgTemp": _avg(temps), "avgLoad": _avg(loads),
            "openAlarms": len(alarm_rows),
            "critAlarms": sum(1 for a in alarm_rows if a.level == "crit"),
        },
        "zoneHealth": zone_health,
        "priorityAlarms": priority,
        "collector": hb,
        "lastSlotAt": last_cycle,
        "cycleNote": f"{len(motors)} 台 · 每 15 分钟采集",
    }


def _avg(vals):
    return round(sum(vals) / len(vals), 1) if vals else None


def _status_counts(motors, latest, line_id):
    c = {"ok": 0, "warn": 0, "crit": 0, "off": 0}
    for m in motors:
        if m.line_id != line_id:
            continue
        l = latest.get(m.id)
        c[l.status if l else "off"] += 1
    return c


async def overview_trend(db: AsyncSession, hours: int = 24) -> dict:
    """全厂平均温度/负载/振动的 24 小时趋势（用小时汇总）。"""
    start = datetime.now(UTC) - timedelta(hours=hours)
    rows = (await db.execute(
        select(SampleHourly).where(SampleHourly.hour_at >= start).order_by(SampleHourly.hour_at)
    )).scalars().all()
    by_hour: dict[datetime, list[SampleHourly]] = {}
    for r in rows:
        by_hour.setdefault(r.hour_at, []).append(r)
    items = []
    for hour, rs in sorted(by_hour.items()):
        temps = [r.temp_avg for r in rs if r.temp_avg is not None]
        loads = [r.load_avg for r in rs if r.load_avg is not None]
        vibs = [r.vib_avg for r in rs if r.vib_avg is not None]
        items.append({
            "hourAt": hour.isoformat(),
            "avgTemp": _avg_f(temps), "avgLoad": _avg_f(loads), "avgVib": _avg_f(vibs),
            "sampleCount": sum(r.sample_count for r in rs),
        })
    return {"items": items}


def _avg_f(vals):
    return round(sum(float(v) for v in vals) / len(vals), 2) if vals else None


async def rule_distribution(db: AsyncSession, days: int = 7) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    rows = (await db.execute(
        select(Alarm.rule_type, Alarm.level, func.count()).where(Alarm.triggered_at >= since).group_by(Alarm.rule_type, Alarm.level)
    )).all()
    out = []
    for rule, level, cnt in rows:
        out.append({"rule": rule, "level": level, "count": cnt})
    return {"days": days, "items": out}


async def close_loop(db: AsyncSession, days: int = 7) -> dict:
    """告警闭环漏斗：触发 → 通知 → 认领 → 闭环。"""
    since = datetime.now(UTC) - timedelta(days=days)
    total = await db.scalar(select(func.count()).select_from(Alarm).where(Alarm.triggered_at >= since))
    auto = await db.scalar(select(func.count()).select_from(Alarm).where(Alarm.triggered_at >= since, Alarm.close_reason == "auto_recovered"))
    manual = await db.scalar(select(func.count()).select_from(Alarm).where(Alarm.triggered_at >= since, Alarm.close_reason == "manual"))
    acked = await db.scalar(select(func.count()).select_from(Alarm).where(Alarm.triggered_at >= since, Alarm.acked_at.is_not(None)))
    return {
        "triggered": int(total or 0), "acked": int(acked or 0),
        "autoClosed": int(auto or 0), "manualClosed": int(manual or 0),
    }


async def analysis_scatter(db: AsyncSession, mode: str = "threshold") -> dict:
    """温度 × 负载散点（threshold 模式为相对阈值百分比）。"""
    rows = (await db.execute(
        select(Motor, MotorLatest)
        .outerjoin(MotorLatest, MotorLatest.motor_id == Motor.id)
        .where(Motor.enabled.is_(True))
    )).all()
    from app.modules.alarm.service import resolve_policy

    items = []
    for m, latest in rows:
        if not latest or latest.temp is None or latest.load_pct is None:
            continue
        policy = await resolve_policy(db, m)
        temp_limit = policy.temp_limit
        items.append({
            "code": m.code, "name": m.name, "power": m.power_class, "zone": m.zone_id,
            "status": latest.status,
            "tempPct": round(float(latest.temp) / temp_limit * 100, 1) if mode == "threshold" else float(latest.temp),
            "loadPct": round(float(latest.load_pct), 1),
            "temp": float(latest.temp), "tempLimit": temp_limit,
        })
    return {"mode": mode, "items": items}


async def analysis_status(db: AsyncSession) -> dict:
    """运行状态与电机状态分布。"""
    rows = (await db.execute(select(MotorLatest.operating_state, MotorLatest.status, func.count()).group_by(
        MotorLatest.operating_state, MotorLatest.status))).all()
    operating = {"running": 0, "standby": 0, "off": 0}
    status = {"ok": 0, "warn": 0, "crit": 0, "off": 0}
    for op, st, cnt in rows:
        operating[op] = operating.get(op, 0) + cnt
        status[st] = status.get(st, 0) + cnt
    return {"operating": operating, "status": status}


async def analysis_heat(db: AsyncSession) -> dict:
    """24 小时 × 产线平均温度热力图。"""
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    rows = (await db.execute(
        select(SampleHourly, Line)
        .join(Motor, Motor.id == SampleHourly.motor_id)
        .join(Line, Line.id == Motor.line_id)
        .where(SampleHourly.hour_at >= start)
    )).all()
    by_line_hour: dict[tuple[str, int], list[float]] = {}
    lines_set = {}
    for h, line in rows:
        if h.temp_avg is None:
            continue
        lines_set[line.code] = line.name
        by_line_hour.setdefault((line.code, h.hour_at.hour), []).append(float(h.temp_avg))
    items = [
        {"line": lc, "hour": hour, "value": round(sum(v) / len(v), 1)}
        for (lc, hour), v in by_line_hour.items()
    ]
    return {"lines": [{"code": k, "name": v} for k, v in sorted(lines_set.items())], "items": items}


async def analysis_power_compare(db: AsyncSession) -> dict:
    """功率类型对比：台数 / 异常率 / 平均指标。"""
    rows = (await db.execute(
        select(Motor.power_class, MotorLatest.status, func.count())
        .outerjoin(MotorLatest, MotorLatest.motor_id == Motor.id)
        .where(Motor.enabled.is_(True))
        .group_by(Motor.power_class, MotorLatest.status)
    )).all()
    agg: dict[str, dict] = {}
    for power, status, cnt in rows:
        a = agg.setdefault(power, {"total": 0, "abnormal": 0, "status": {"ok": 0, "warn": 0, "crit": 0, "off": 0}})
        a["total"] += cnt
        a["status"][status or "off"] += cnt
        if status in ("warn", "crit"):
            a["abnormal"] += cnt
    return {
        "items": [
            {"power": p, **v, "abnormalRate": round(v["abnormal"] / v["total"] * 100, 1) if v["total"] else None}
            for p, v in sorted(agg.items())
        ]
    }


async def analysis_alarm_week(db: AsyncSession) -> dict:
    """近 7 天每天告警数（按级别）。"""
    since = (datetime.now(UTC) - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (await db.execute(
        select(Alarm.triggered_at, Alarm.level).where(Alarm.triggered_at >= since)
    )).all()
    days: dict[str, dict] = {}
    for ts, level in rows:
        key = ts.strftime("%m-%d")
        d = days.setdefault(key, {"crit": 0, "warn": 0, "info": 0})
        d[level] = d.get(level, 0) + 1
    return {"items": [{"day": k, **v} for k, v in sorted(days.items())]}


async def topology(db: AsyncSession) -> dict:
    """设备与链路拓扑：网关 → 电机 → 传感器。"""
    gateways = (await db.execute(select(Gateway).order_by(Gateway.code))).scalars().all()
    sensors = (await db.execute(select(Sensor))).scalars().all()
    motors = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
    latest = {l.motor_id: l for l in (await db.execute(select(MotorLatest))).scalars()}
    nodes = []
    for g in gateways:
        gw_motors = {}
        for s in sensors:
            if s.gateway_id != g.id:
                continue
            m = motors.get(s.motor_id)
            if not m:
                continue
            l = latest.get(m.id)
            entry = gw_motors.setdefault(m.code, {"code": m.code, "name": m.name, "status": l.status if l else "off", "sensors": []})
            entry["sensors"].append({"code": s.code, "kind": s.kind, "enabled": s.enabled})
        nodes.append({
            "code": g.code, "name": g.name, "host": g.host, "port": g.port, "framer": g.framer,
            "enabled": g.enabled, "breakerOpen": g.breaker_opened_at is not None,
            "consecutiveFailures": g.consecutive_failures, "lastOkAt": g.last_ok_at,
            "motorCount": len(gw_motors), "sensorCount": sum(1 for s in sensors if s.gateway_id == g.id),
            "motors": list(gw_motors.values()),
        })
    return {"gateways": nodes}


async def system_status(db: AsyncSession) -> dict:
    """顶栏状态：collector 心跳、上轮周期、飞书长连接。"""
    from app.modules.collect.models import Cycle
    from app.modules.notify.feishu import ws_connected

    hb = await get_heartbeats(db)
    last_cycle = (await db.execute(
        select(Cycle).where(Cycle.status.in_(("completed", "late"))).order_by(Cycle.started_at.desc()).limit(1)
    )).scalar_one_or_none()
    return {
        **hb,
        "feishuWs": ws_connected(),
        "lastCycle": {
            "slotAt": last_cycle.slot_at, "finishedAt": last_cycle.finished_at,
            "durationMs": last_cycle.duration_ms, "status": last_cycle.status,
            "ok": last_cycle.ok_sensors, "total": last_cycle.total_sensors,
        } if last_cycle else None,
    }
