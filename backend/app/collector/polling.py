"""采集周期主流程：墙钟对齐 → 网关并行 → 传感器串行 → 落库 → 快照 → 规则 → 通知。"""
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collector.modbus_client import GatewayConnection, SensorReadResult, channels_for, decode_registers
from app.core.log import get_logger
from app.modules.alarm import service as alarm_service
from app.modules.alarm.rules import MotorSnapshot, Policy, avg_current
from app.modules.alarm.service import resolve_policy
from app.modules.asset.models import Gateway, Motor, Sensor
from app.modules.collect.models import (
    CollectorStatus,
    Cycle,
    GatewayCycleStat,
    ReadFailure,
    Retry,
    SensorStatus,
    get_setting,
)
from app.modules.notify.service import dispatch_pending
from app.modules.series.models import MotorLatest, MotorSample
from app.modules.series.service import (
    operating_state_of,
    refresh_latest_status,
    upsert_latest,
    write_samples,
)

log = get_logger("collector")

_breakers: dict[int, dict] = {}  # gateway_id -> {"open_until": dt}


def align_slot(now: datetime, period_min: int) -> datetime:
    """按墙钟对齐槽位（15 分钟即 :00/:15/:30/:45）。"""
    period_s = period_min * 60
    ts = int(now.timestamp())
    return datetime.fromtimestamp(ts - ts % period_s, tz=UTC)


async def load_settings(db: AsyncSession) -> dict:
    defaults = {"period_min": 15, "read_timeout_s": 3.0, "cycle_budget_ratio": 0.6,
                "retry_backoff_min": [1, 3, 9], "retry_max_attempts": 3,
                "breaker_threshold": 5, "breaker_cooldown_s": 60}
    cfg = await get_setting(db, "collect", {})
    defaults.update(cfg)
    return defaults


async def read_sensor(conn: GatewayConnection, sensor: Sensor, timeout: float) -> SensorReadResult:
    """单传感器块读 + 解码。"""
    res = SensorReadResult(sensor_id=sensor.id, motor_id=sensor.motor_id, gateway_id=sensor.gateway_id)
    try:
        raw = await conn.read_registers(sensor.slave_id, sensor.register_address, sensor.register_count, timeout)
    except ConnectionError as e:
        res.error_type, res.error_msg = "connect_failed", str(e)
        return res
    except TimeoutError:
        res.error_type, res.error_msg = "timeout", f"读取超时 {timeout:g}s"
        return res
    except ValueError as e:
        res.error_type, res.error_msg = "exception", str(e)[:200]
        return res
    try:
        values = decode_registers(raw, sensor.data_type, sensor.byte_order)
        res.channels = channels_for(sensor.kind, values, sensor.scale)
        if not res.channels:
            res.error_type, res.error_msg = "bad_value", "通道映射为空"
            return res
    except Exception as e:
        res.error_type, res.error_msg = "bad_value", f"解码失败 {e}"
        return res
    res.ok = True
    return res


async def poll_gateway(
    conn: GatewayConnection, sensors: list[Sensor], cfg: dict
) -> tuple[list[SensorReadResult], bool, bool]:
    """一个网关内的全部传感器串行读取。返回 (结果, 本周期连通, 熔断是否触发)。"""
    gw_id = conn.key
    now = datetime.now(UTC)
    br = _breakers.get(gw_id)
    results: list[SensorReadResult] = []

    def fail_all(err: str) -> list[SensorReadResult]:
        return [
            SensorReadResult(sensor_id=s.id, motor_id=s.motor_id, gateway_id=gw_id,
                             ok=False, error_type="connect_failed", error_msg=err)
            for s in sensors
        ]

    if br and br.get("open_until") and br["open_until"] > now:
        # 熔断打开期间不发起读取
        return fail_all("gateway breaker open"), False, False

    if not await conn.connect(timeout=cfg["read_timeout_s"]):
        br = _breakers.setdefault(gw_id, {"failures": 0})
        br["failures"] = br.get("failures", 0) + 1
        tripped = False
        if br["failures"] >= cfg["breaker_threshold"]:
            br["open_until"] = now + timedelta(seconds=cfg["breaker_cooldown_s"])
            br["failures"] = 0
            tripped = True
            log.warning("breaker opened", gateway=gw_id, cooldown_s=cfg["breaker_cooldown_s"])
        return fail_all("connect failed"), False, tripped

    # 冷却结束后的首次成功 → 清 breaker
    if br:
        br["failures"] = 0
        br["open_until"] = None

    connected = True
    for s in sensors:
        if not s.enabled:
            continue
        res = await read_sensor(conn, s, cfg["read_timeout_s"])
        results.append(res)
        if res.error_type == "connect_failed":
            connected = False
            conn_fail = _breakers.setdefault(gw_id, {"failures": 0})
            conn_fail["failures"] = conn_fail.get("failures", 0) + 1
            if conn_fail["failures"] >= cfg["breaker_threshold"]:
                conn_fail["open_until"] = now + timedelta(seconds=cfg["breaker_cooldown_s"])
                conn_fail["failures"] = 0
                log.warning("breaker opened mid-cycle", gateway=gw_id)
                # 剩余传感器直接标记失败
                remaining = {x.id for x in sensors[len(results):]}
                for x in sensors[len(results):]:
                    results.append(SensorReadResult(sensor_id=x.id, motor_id=x.motor_id, gateway_id=gw_id,
                                                    ok=False, error_type="connect_failed", error_msg="breaker open mid-cycle"))
                break
    return results, connected, False


async def run_cycle(maker: async_sessionmaker[AsyncSession], slot_at: datetime, reason: str = "schedule") -> int | None:
    """执行一个采集周期，返回 cycle_id。"""
    t0 = datetime.now(UTC)
    async with maker() as db:
        cfg = await load_settings(db)
        # 周期记录（槽位唯一，重复触发跳过）
        existing = (await db.execute(select(Cycle).where(Cycle.slot_at == slot_at))).scalar_one_or_none()
        if existing:
            log.info("cycle exists, skip", slot=str(slot_at))
            return None
        sensors = (await db.execute(select(Sensor).where(Sensor.enabled.is_(True)))).scalars().all()
        gateways = (await db.execute(select(Gateway).where(Gateway.enabled.is_(True)))).scalars().all()
        cycle = Cycle(slot_at=slot_at, status="running", total_sensors=len(sensors), triggered_by=reason)
        db.add(cycle)
        await db.flush()
        cycle_id = cycle.id
        await db.execute(
            update(CollectorStatus).values(current_cycle_id=cycle_id, last_heartbeat_at=datetime.now(UTC)).where(CollectorStatus.id == 1)
        )
        await db.commit()

    sensors_by_gw: dict[int, list[Sensor]] = {}
    for s in sensors:
        sensors_by_gw.setdefault(s.gateway_id, []).append(s)

    # 并行轮询（每网关一个任务，网关内串行）
    conns = {g.id: GatewayConnection(g) for g in gateways}
    tasks = {
        gw.id: asyncio.create_task(poll_gateway(conns[gw.id], sensors_by_gw.get(gw.id, []), cfg))
        for gw in gateways
    }
    results_by_gw: dict[int, tuple[list[SensorReadResult], bool, bool]] = {}
    for gw_id, task in tasks.items():
        try:
            results_by_gw[gw_id] = await task
        except Exception as e:
            log.error("gateway task crashed", gateway=gw_id, error=str(e))
            results_by_gw[gw_id] = (
                [SensorReadResult(sensor_id=s.id, motor_id=s.motor_id, gateway_id=gw_id, ok=False,
                                  error_type="connect_failed", error_msg=f"task crash {e}")
                 for s in sensors_by_gw.get(gw_id, [])],
                False, False,
            )

    all_results = [r for rs, _, _ in results_by_gw.values() for r in rs]
    ok_results = [r for r in all_results if r.ok]

    # ---- 落库 ----
    async with maker() as db:
        motors = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
        now = datetime.now(UTC)
        for gw_id, (results, connected, tripped) in results_by_gw.items():
            gw = await db.get(Gateway, gw_id)
            if gw:
                gw.last_ok_at = now if connected else gw.last_ok_at
                if not connected:
                    gw.consecutive_failures = (gw.consecutive_failures or 0) + 1
                else:
                    gw.consecutive_failures = 0
            db.add(GatewayCycleStat(
                cycle_id=cycle_id, gateway_id=gw_id,
                duration_ms=int((now - t0).total_seconds() * 1000),
                ok_sensors=sum(1 for r in results if r.ok),
                failed_sensors=sum(1 for r in results if not r.ok),
                breaker_tripped=tripped,
            ))
            # 链路告警：网关连通性（每周期记一次）
            await alarm_service.note_gateway_cycle(db, gw_id, connected, gw.name if gw else f"GW-{gw_id}", now)

        # 传感器状态 + 失败记录 + 补采队列
        for r in all_results:
            st = await db.get(SensorStatus, r.sensor_id)
            if st is None:
                st = SensorStatus(sensor_id=r.sensor_id)
                db.add(st)
            st.last_read_at = now
            if r.ok:
                st.last_ok_at = now
                st.consecutive_failures = 0
                st.last_error_type = None
                st.last_error_msg = None
                st.ok_24h += 1
                st.status = "ok"
            else:
                st.consecutive_failures += 1
                st.last_error_type = r.error_type
                st.last_error_msg = r.error_msg[:250]
                st.fail_24h += 1
                st.status = "down" if st.consecutive_failures >= 3 else "degraded"
                db.add(ReadFailure(cycle_id=cycle_id, sensor_id=r.sensor_id, error_type=r.error_type,
                                   error_msg=r.error_msg[:250], attempt=0))
                # 补采队列（同槽位去重）
                has_retry = (await db.execute(
                    select(Retry).where(Retry.sensor_id == r.sensor_id, Retry.slot_at == slot_at, Retry.status == "pending")
                )).scalar_one_or_none()
                if not has_retry:
                    backoff = cfg["retry_backoff_min"]
                    delay = backoff[0] if backoff else 1
                    db.add(Retry(cycle_id=cycle_id, slot_at=slot_at, sensor_id=r.sensor_id,
                                 attempt=1, next_attempt_at=now + timedelta(minutes=delay),
                                 last_error=r.error_msg[:250]))
            # 链路告警：传感器通信（网关在线时）
            motor = motors.get(r.motor_id)
            gateway_connected = dict((gid, c) for gid, (_, c, _) in results_by_gw.items()).get(r.gateway_id, False)
            await alarm_service.note_sensor_cycle(
                db, r.sensor_id, motor, f"sensor#{r.sensor_id}", failed=not r.ok,
                gateway_online=gateway_connected, now=now,
            )

        # 样本与快照：按电机聚合通道
        by_motor: dict[int, dict] = {}
        for r in ok_results:
            agg = by_motor.setdefault(r.motor_id, {})
            agg.update(r.channels)
        total_quality = len(sensors_by_gw)
        rows = []
        for motor_id, channels in by_motor.items():
            m = motors.get(motor_id)
            if not m:
                continue
            expected = {"temp", "current_a", "current_b", "current_c", "vib_x", "vib_y", "vib_z"}
            got = set(channels.keys())
            quality = 0 if expected <= got else 1
            rows.append({"motor_id": motor_id, **channels, "quality": quality})
            await upsert_latest(db, m, slot_at, channels | {"quality": quality})
        await write_samples(db, cycle_id, slot_at, rows)
        await refresh_latest_status(db)

        # 周期收尾
        duration_ms = int((datetime.now(UTC) - t0).total_seconds() * 1000)
        budget_ms = cfg["period_min"] * 60 * 1000 * cfg["cycle_budget_ratio"]
        cyc = await db.get(Cycle, cycle_id)
        cyc.status = "late" if duration_ms > budget_ms else "completed"
        cyc.finished_at = datetime.now(UTC)
        cyc.duration_ms = duration_ms
        cyc.ok_sensors = len(ok_results)
        cyc.failed_sensors = len(all_results) - len(ok_results)
        await db.execute(update(CollectorStatus).values(current_cycle_id=None, last_heartbeat_at=datetime.now(UTC)).where(CollectorStatus.id == 1))
        await db.commit()
        log.info("cycle done", cycle=cycle_id, slot=str(slot_at), duration_ms=duration_ms,
                 ok=cyc.ok_sensors, failed=cyc.failed_sensors)

    # ---- 规则判定（状态类） ----
    await evaluate_condition_rules(maker, slot_at)
    # ---- 通知立即派发 ----
    async with maker() as db:
        await dispatch_pending(db)
        await db.commit()
    return cycle_id


async def evaluate_condition_rules(maker: async_sessionmaker[AsyncSession], slot_at: datetime) -> None:
    """按 motor_latest 对全部电机做状态类规则判定。"""
    async with maker() as db:
        motors = (await db.execute(select(Motor).where(Motor.enabled.is_(True)))).scalars().all()
        latest = {l.motor_id: l for l in (await db.execute(select(MotorLatest))).scalars()}
        since = datetime.now(UTC) - timedelta(hours=24)
        samples = (await db.execute(
            select(MotorSample.motor_id, MotorSample.slot_at, MotorSample.temp)
            .where(MotorSample.slot_at >= since)
            .order_by(MotorSample.motor_id, MotorSample.slot_at)
        )).all()
        temps_by_motor: dict[int, list[float]] = {}
        for mid, _slot, temp in samples:
            if temp is not None:
                temps_by_motor.setdefault(mid, []).append(float(temp))
        now = datetime.now(UTC)
        from app.modules.series.models import MotorBaseline
        baselines: dict[int, dict] = {}
        bls = (await db.execute(select(MotorBaseline).where(MotorBaseline.operating_state == "running"))).scalars().all()
        for b in bls:
            baselines.setdefault(b.motor_id, {})[b.metric] = float(b.mean)

        for m in motors:
            l = latest.get(m.id)
            if not l:
                continue
            policy = await resolve_policy(db, m)
            snapshot = MotorSnapshot(
                rated_current_a=m.rated_current_a,
                off_current_max_a=m.off_current_max_a,
                running_current_min_a=m.running_current_min_a,
                temp=float(l.temp) if l.temp is not None else None,
                current_a=float(l.current_a) if l.current_a is not None else None,
                current_b=float(l.current_b) if l.current_b is not None else None,
                current_c=float(l.current_c) if l.current_c is not None else None,
                vib_x=float(l.vib_x) if l.vib_x is not None else None,
                vib_y=float(l.vib_y) if l.vib_y is not None else None,
                vib_z=float(l.vib_z) if l.vib_z is not None else None,
                vib_total=float(l.vib_total) if l.vib_total is not None else None,
                operating_state=l.operating_state,
                temp_history_24h=temps_by_motor.get(m.id, [])[-96:],
                baseline=baselines.get(m.id, {}),
            )
            await alarm_service.evaluate_motor(db, m, policy, snapshot, now)
        await db.commit()
