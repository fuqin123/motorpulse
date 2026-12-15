"""collector 辅助任务：补采、召测、看门狗、汇总、基线、保留策略、升级、通知兜底。"""
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collector.modbus_client import GatewayConnection, channels_for
from app.collector.polling import load_settings, read_sensor
from app.core.log import get_logger
from app.modules.alarm import service as alarm_service
from app.modules.asset.models import Gateway, Motor, Sensor
from app.modules.collect.models import (
    CollectorStatus,
    Command,
    Cycle,
    ReadFailure,
    Retry,
)
from app.modules.notify.service import dispatch_pending, send_silent_summaries
from app.modules.series.models import MotorLatest, MotorSample
from app.modules.series.service import (
    backfill_sample,
    compute_baselines,
    drop_old_partitions,
    refresh_latest_status,
    rollup_hour,
    upsert_latest,
)

log = get_logger("collector.jobs")


# ---------------- 补采 ----------------


async def retry_scan(maker: async_sessionmaker[AsyncSession]) -> None:
    """每 15 秒：执行到期的补采，退避 1/3/9 分钟、最多 3 次；超过 2 个周期作废。"""
    async with maker() as db:
        cfg = await load_settings(db)
        now = datetime.now(UTC)
        max_slot_age = timedelta(minutes=cfg["period_min"] * 2)
        rows = (await db.execute(
            select(Retry).where(Retry.status == "pending", Retry.next_attempt_at <= now).limit(20)
        )).scalars().all()
        if not rows:
            return
        sensors = {s.id: s for s in (await db.execute(select(Sensor))).scalars()}
        gateways = {g.id: g for g in (await db.execute(select(Gateway).where(Gateway.enabled.is_(True)))).scalars()}
        conns: dict[int, GatewayConnection] = {}
        affected_motors: set[int] = set()
        recovered = 0
        for r in rows:
            s = sensors.get(r.sensor_id)
            if not s or s.gateway_id not in gateways:
                r.status = "failed"
                r.last_error = "sensor or gateway disabled/missing"
                continue
            if now - r.slot_at > max_slot_age:
                r.status = "expired"
                continue
            conn = conns.get(s.gateway_id)
            if conn is None:
                conn = GatewayConnection(gateways[s.gateway_id])
                conns[s.gateway_id] = conn
            res = await read_sensor(conn, s, cfg["read_timeout_s"])
            if res.ok:
                await backfill_sample(db, r.slot_at, s.motor_id, res.channels)
                # 修正该槽位该电机的 quality
                await _recompute_quality(db, s.motor_id, r.slot_at)
                r.status = "done"
                recovered += 1
                affected_motors.add(s.motor_id)
            else:
                backoff = cfg["retry_backoff_min"]
                r.attempt += 1
                if r.attempt > cfg["retry_max_attempts"]:
                    r.status = "failed"
                    r.last_error = res.error_msg[:250]
                else:
                    r.next_attempt_at = now + timedelta(minutes=backoff[min(r.attempt - 1, len(backoff) - 1)])
                    r.last_error = res.error_msg[:250]
        if recovered:
            await refresh_latest_status(db)
        await db.commit()
        if rows:
            log.info("retry scan", picked=len(rows), recovered=recovered)
        # 补采完成后的复判（受影响电机）
        if affected_motors:
            await _reevaluate_motors(maker, affected_motors)


async def _recompute_quality(db: AsyncSession, motor_id: int, slot_at: datetime) -> None:
    row = (await db.execute(
        select(MotorSample).where(MotorSample.motor_id == motor_id, MotorSample.slot_at == slot_at)
    )).scalar_one_or_none()
    if not row:
        return
    expected = {"temp", "current_a", "current_b", "current_c", "vib_x", "vib_y", "vib_z"}
    got = {c for c in expected if getattr(row, c) is not None}
    row.quality = 0 if expected <= got else 1


async def _reevaluate_motors(maker: async_sessionmaker[AsyncSession], motor_ids: set[int]) -> None:
    from app.collector.polling import evaluate_condition_rules  # 局部导入避免环

    await evaluate_condition_rules(maker, datetime.now(UTC).replace(microsecond=0))


# ---------------- 召测 ----------------


async def command_scan(maker: async_sessionmaker[AsyncSession]) -> None:
    """每 3 秒：执行召测命令。结果写 commands.result，不进 15 分钟序列。"""
    async with maker() as db:
        # 清理卡死的 running（进程崩溃遗留）
        stale_before = datetime.now(UTC) - timedelta(seconds=60)
        stale = (await db.execute(
            select(Command).where(Command.status == "running", Command.updated_at < stale_before)
        )).scalars().all()
        for cmd in stale:
            cmd.status = "failed"
            cmd.result = {"error": "collector restarted mid-command"}
        cmds = (await db.execute(
            select(Command).where(Command.status == "queued").order_by(Command.id).limit(5)
        )).scalars().all()
        if not cmds:
            return
        cfg = await load_settings(db)
        for cmd in cmds:
            cmd.status = "running"
            await db.commit()
            try:
                if cmd.type == "poll_motor":
                    cmd.result = await _cmd_poll_motor(db, cmd.target_id, cfg)
                elif cmd.type == "poll_gateway":
                    cmd.result = await _cmd_poll_gateway(db, cmd.target_id, cfg)
                elif cmd.type == "poll_sensor":
                    cmd.result = await _cmd_poll_sensor(db, cmd.target_id, cfg)
                cmd.status = "done"
            except Exception as e:
                cmd.status = "failed"
                cmd.result = {"error": str(e)[:250]}
            await db.commit()
            await refresh_latest_status(db)
            await db.commit()


async def _cmd_poll_motor(db: AsyncSession, motor_id: int, cfg: dict) -> dict:
    motor = await db.get(Motor, motor_id)
    if not motor:
        raise RuntimeError("motor missing")
    sensors = (await db.execute(
        select(Sensor).where(Sensor.motor_id == motor_id, Sensor.enabled.is_(True))
    )).scalars().all()
    gateways = {g.id: g for g in (await db.execute(select(Gateway))).scalars()}
    channels: dict = {}
    errors = []
    for s in sensors:
        g = gateways.get(s.gateway_id)
        if not g:
            errors.append({"sensor": s.code, "error": "gateway missing"})
            continue
        conn = GatewayConnection(g)
        res = await read_sensor(conn, s, cfg["read_timeout_s"])
        if res.ok:
            channels.update(res.channels)
        else:
            errors.append({"sensor": s.code, "error": f"{res.error_type}: {res.error_msg}"})
        await conn.close()
    if channels:
        await upsert_latest(db, motor, datetime.now(UTC).replace(microsecond=0), channels | {"quality": 1 if errors else 0})
    return {"motor": motor.code, "channels": channels, "errors": errors, "at": datetime.now(UTC).isoformat()}


async def _cmd_poll_gateway(db: AsyncSession, gateway_id: int, cfg: dict) -> dict:
    gw = await db.get(Gateway, gateway_id)
    if not gw:
        raise RuntimeError("gateway missing")
    conn = GatewayConnection(gw)
    t0 = datetime.now(UTC)
    ok = await conn.connect(timeout=cfg["read_timeout_s"])
    ms = int((datetime.now(UTC) - t0).total_seconds() * 1000)
    await conn.close()
    return {"gateway": gw.code, "ok": ok, "latencyMs": ms if ok else None}


async def _cmd_poll_sensor(db: AsyncSession, sensor_id: int, cfg: dict) -> dict:
    s = await db.get(Sensor, sensor_id)
    if not s:
        raise RuntimeError("sensor missing")
    gw = await db.get(Gateway, s.gateway_id)
    conn = GatewayConnection(gw)
    res = await read_sensor(conn, s, cfg["read_timeout_s"])
    await conn.close()
    return {"sensor": s.code, "ok": res.ok, "channels": res.channels,
            "error": f"{res.error_type}: {res.error_msg}" if not res.ok else None}


# ---------------- 看门狗 / 心跳 ----------------


async def watchdog(maker: async_sessionmaker[AsyncSession]) -> None:
    """每 30 秒：标记超预算周期 late；写心跳。"""
    async with maker() as db:
        cfg = await load_settings(db)
        now = datetime.now(UTC)
        budget = timedelta(minutes=cfg["period_min"]) * cfg["cycle_budget_ratio"]
        running = (await db.execute(select(Cycle).where(Cycle.status == "running"))).scalars().all()
        for c in running:
            if now - c.started_at > budget:
                c.status = "late"
                log.warning("cycle marked late", cycle=c.id)
        hb = await db.get(CollectorStatus, 1)
        if hb is None:
            import os

            hb = CollectorStatus(id=1, pid=os.getpid())
            db.add(hb)
        hb.last_heartbeat_at = now
        await db.commit()


# ---------------- 周期任务 ----------------


async def rollup_job(maker: async_sessionmaker[AsyncSession]) -> None:
    """每小时 :05：汇总上一小时。"""
    async with maker() as db:
        prev_hour = (datetime.now(UTC) - timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        n = await rollup_hour(db, prev_hour)
        await db.commit()
        log.info("rollup done", hour=str(prev_hour), motors=n)


async def baseline_job(maker: async_sessionmaker[AsyncSession]) -> None:
    """每日 02:00：重算近 30 天基线。"""
    async with maker() as db:
        n = await compute_baselines(db, days=30)
        await db.commit()
        log.info("baselines computed", entries=n)


async def retention_job(maker: async_sessionmaker[AsyncSession]) -> None:
    """每日 02:30：DROP 旧分区；清理 read_failures(30d) / notifications(180d)。"""
    dropped = await drop_old_partitions(months_keep=6)
    from app.modules.series.service import cleanup_old_rows

    async with maker() as db:
        await cleanup_old_rows(db)
        await db.commit()
    log.info("retention done", dropped=dropped)


async def partition_ensure_job(maker: async_sessionmaker[AsyncSession]) -> None:
    """每周一：预建下月分区。"""
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.core.config import get_settings
    from app.modules.series.partitions import ensure_partitions_sync

    engine = create_async_engine(get_settings().database_url)

    def _ensure_sync(conn):
        return ensure_partitions_sync(conn, months_ahead=2)

    async with engine.begin() as conn:
        created = await conn.run_sync(_ensure_sync)
    await engine.dispose()
    if created:
        log.info("partitions created", partitions=created)


async def escalation_job(maker: async_sessionmaker[AsyncSession]) -> None:
    """每 60 秒：超时未认领告警升级。"""
    async with maker() as db:
        n = await alarm_service.escalate_if_due(db, datetime.now(UTC))
        await db.commit()
        if n:
            log.info("escalated alarms", count=n)


async def notify_dispatch_job(maker: async_sessionmaker[AsyncSession]) -> None:
    """每 30 秒兜底：派发待发通知 + 静默摘要。"""
    async with maker() as db:
        sent = await dispatch_pending(db)
        summaries = await send_silent_summaries(db)
        await db.commit()
        if sent or summaries:
            log.info("notify dispatched", sent=sent, summaries=summaries)
