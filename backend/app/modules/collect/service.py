"""collect 模块服务：召测命令入队 / SLI 计算 / 健康查询。"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.collect.models import (
    CollectorStatus,
    Command,
    Cycle,
    ReadFailure,
    Retry,
    SensorStatus,
    Setting,
)


async def enqueue_command(db: AsyncSession, type_: str, target_id: int, requested_by: str = "") -> int:
    cmd = Command(type=type_, target_id=target_id, requested_by=requested_by)
    db.add(cmd)
    await db.flush()
    return cmd.id


async def get_heartbeats(db: AsyncSession) -> dict:
    row = await db.get(CollectorStatus, 1)
    if not row:
        return {"collectorOnline": False}
    online = bool(row.last_heartbeat_at and datetime.now(UTC) - row.last_heartbeat_at < timedelta(seconds=90))
    return {
        "collectorOnline": online,
        "lastHeartbeatAt": row.last_heartbeat_at,
        "pid": row.pid,
        "version": row.version,
        "feishuWsConnected": row.feishu_ws_connected,
        "currentCycleId": row.current_cycle_id,
        "startedAt": row.started_at,
    }


async def compute_sli(db: AsyncSession, hours: int = 24) -> dict:
    """采集健康 SLI（口径见 ARCHITECTURE 8.6）。

    - 周期完成率：未超预算完成周期 / 应执行周期
    - 传感器成功率：主周期成功+补采成功 / 应读次数
    - 数据新鲜度 p95：各传感器 last_ok_at 距今的 95 分位
    - 补采恢复率：done / (done + failed)
    - 平均周期耗时：最近 20 个周期均值
    """
    now = datetime.now(UTC)
    since = now - timedelta(hours=hours)

    cycles = (await db.execute(
        select(Cycle).where(Cycle.started_at >= since).order_by(Cycle.started_at)
    )).scalars().all()

    # 应执行周期数：按启用传感器数 ×（窗口内理论周期数）近似，以实际 cycles 记录为准更贴近现状
    expected_cycles = len(cycles)
    on_time = sum(1 for c in cycles if c.status == "completed")
    cycle_rate = (on_time / expected_cycles * 100) if expected_cycles else None

    # 传感器成功率
    total = await db.scalar(
        select(func.coalesce(func.sum(Cycle.total_sensors), 0)).where(Cycle.started_at >= since, Cycle.status.in_(("completed", "late")))
    )
    ok_main = await db.scalar(
        select(func.coalesce(func.sum(Cycle.ok_sensors), 0)).where(Cycle.started_at >= since, Cycle.status.in_(("completed", "late")))
    )
    total = int(total or 0)
    ok_main = int(ok_main or 0)
    retry_done = await db.scalar(select(func.count()).select_from(Retry).where(Retry.status == "done", Retry.next_attempt_at >= since))
    retry_failed = await db.scalar(select(func.count()).select_from(Retry).where(Retry.status == "failed", Retry.next_attempt_at >= since))
    retry_done = int(retry_done or 0)
    retry_failed = int(retry_failed or 0)
    sensor_rate = ((ok_main + retry_done) / total * 100) if total else None
    main_rate = (ok_main / total * 100) if total else None

    # 数据新鲜度 p95
    ages = (await db.execute(select(SensorStatus.last_ok_at).where(SensorStatus.last_ok_at.is_not(None)))).scalars().all()
    age_secs = sorted(max(0.0, (now - a).total_seconds()) for a in ages)
    if age_secs:
        idx = max(0, math_ceil(len(age_secs) * 0.95) - 1)
        fresh_p95 = age_secs[idx]
    else:
        fresh_p95 = None

    backfill_rate = (retry_done / (retry_done + retry_failed) * 100) if (retry_done + retry_failed) else None
    durations = [c.duration_ms for c in cycles[-20:] if c.duration_ms]
    avg_duration_ms = int(sum(durations) / len(durations)) if durations else None

    return {
        "windowHours": hours,
        "cycleCount": expected_cycles,
        "cycleRate": round(cycle_rate, 2) if cycle_rate is not None else None,
        "sensorReads": total,
        "sensorSuccessRate": round(sensor_rate, 2) if sensor_rate is not None else None,
        "mainCycleSuccessRate": round(main_rate, 2) if main_rate is not None else None,
        "freshnessP95Sec": int(fresh_p95) if fresh_p95 is not None else None,
        "retriesDone": retry_done,
        "retriesFailed": retry_failed,
        "backfillRecoveryRate": round(backfill_rate, 2) if backfill_rate is not None else None,
        "avgCycleDurationMs": avg_duration_ms,
    }


def math_ceil(v: float) -> int:
    import math

    return math.ceil(v)


async def recent_cycles(db: AsyncSession, limit: int = 30) -> list[Cycle]:
    rows = await db.execute(select(Cycle).order_by(Cycle.started_at.desc()).limit(limit))
    return list(rows.scalars())


async def gateway_breaker_states(db: AsyncSession) -> list[dict]:
    from app.modules.asset.models import Gateway

    rows = (await db.execute(select(Gateway).order_by(Gateway.code))).scalars().all()
    out = []
    for g in rows:
        opened = g.breaker_opened_at is not None
        out.append({
            "id": g.id, "code": g.code, "name": g.name, "host": g.host, "port": g.port,
            "framer": g.framer, "enabled": g.enabled, "consecutiveFailures": g.consecutive_failures,
            "breakerOpen": opened, "breakerOpenedAt": g.breaker_opened_at, "lastOkAt": g.last_ok_at,
        })
    return out


async def sensor_health_top(db: AsyncSession, limit: int = 50) -> list[dict]:
    """按成功率升序的传感器健康。"""
    rows = await db.execute(
        select(SensorStatus)
        .where(SensorStatus.ok_24h + SensorStatus.fail_24h > 0)
        .order_by((SensorStatus.ok_24h * 1.0 / func.greatest(SensorStatus.ok_24h + SensorStatus.fail_24h, 1)).asc())
        .limit(limit)
    )
    return list(rows.scalars())


async def recent_retries(db: AsyncSession, limit: int = 50) -> list[Retry]:
    rows = await db.execute(select(Retry).order_by(Retry.next_attempt_at.desc()).limit(limit))
    return list(rows.scalars())


async def recent_read_failures(db: AsyncSession, limit: int = 100) -> list[ReadFailure]:
    rows = await db.execute(select(ReadFailure).order_by(ReadFailure.created_at.desc()).limit(limit))
    return list(rows.scalars())
