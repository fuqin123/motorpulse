"""样本写入、快照更新、小时汇总、序列查询、基线。"""
import math
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_engine
from app.core.log import get_logger
from app.modules.asset.models import Motor
from app.modules.series.models import MotorBaseline, MotorLatest, MotorSample, SampleHourly

log = get_logger("series")


# ---------------- 派生指标（纯函数，便于单测） ----------------


def vib_total_of(x: float | None, y: float | None, z: float | None) -> float | None:
    vals = [v for v in (x, y, z) if v is not None]
    if not vals:
        return None
    return round(math.sqrt(sum(v * v for v in vals)), 2)


def avg_current_of(a, b, c) -> float | None:
    vals = [v for v in (a, b, c) if v is not None]
    if not vals:
        return None
    return round(sum(vals) / len(vals), 1)


def load_pct_of(avg: float | None, rated: float | None) -> float | None:
    if avg is None or not rated:
        return None
    return round(avg / rated * 100, 1)


def imbalance_pct_of(a, b, c) -> float | None:
    vals = [v for v in (a, b, c) if v is not None]
    if len(vals) != 3:
        return None
    avg = sum(vals) / 3
    if avg == 0:
        return 0.0
    dev = max(abs(v - avg) for v in vals)
    return round(dev / avg * 100, 1)


def operating_state_of(avg: float | None, off_max: float, run_min: float) -> str:
    """电流阈值判定：停机 / 待机 / 运行（与现有系统一致）。"""
    if avg is None:
        return "off"
    if avg < off_max:
        return "off"
    if run_min > 0 and avg >= run_min:
        return "running"
    return "standby"


# ---------------- 写入 ----------------


async def upsert_latest(db: AsyncSession, motor: Motor, slot_at: datetime, values: dict) -> None:
    """由采集结果更新 motor_latest（部分字段可为 None 表示该周期缺失）。"""
    temp = values.get("temp")
    ca, cb, cc = values.get("current_a"), values.get("current_b"), values.get("current_c")
    vx, vy, vz = values.get("vib_x"), values.get("vib_y"), values.get("vib_z")
    avg = avg_current_of(ca, cb, cc)
    vt = vib_total_of(vx, vy, vz)
    quality = values.get("quality", 0)
    data = dict(
        slot_at=slot_at,
        temp=temp,
        current_a=ca, current_b=cb, current_c=cc,
        avg_current=avg,
        load_pct=load_pct_of(avg, motor.rated_current_a),
        imbalance_pct=imbalance_pct_of(ca, cb, cc),
        vib_x=vx, vib_y=vy, vib_z=vz,
        vib_total=vt,
        operating_state=operating_state_of(avg, motor.off_current_max_a, motor.running_current_min_a),
        quality=quality,
        updated_at=datetime.now(UTC),
    )
    stmt = pg_insert(MotorLatest).values(motor_id=motor.id, **data)
    stmt = stmt.on_conflict_do_update(index_elements=[MotorLatest.motor_id], set_={k: v for k, v in data.items()})
    await db.execute(stmt)


async def refresh_latest_status(db: AsyncSession, motor_ids: list[int] | None = None) -> None:
    """按未闭环告警 + 确认中规则 + 数据新鲜度推导 status（8.4）。"""
    from app.modules.alarm.models import Alarm, AlarmRuleState
    from app.modules.collect.models import get_setting as get_collect_setting

    period_min = (await get_collect_setting(db, "collect", {})).get("period_min", 15)
    stale_after = timedelta(minutes=period_min * 2)

    active = (await db.execute(
        select(Alarm.motor_id, Alarm.level).where(Alarm.status != "closed", Alarm.motor_id.is_not(None))
    )).all()
    breaching = (await db.execute(
        select(AlarmRuleState.motor_id).where(AlarmRuleState.consecutive_count > 0, AlarmRuleState.motor_id.is_not(None))
    )).all()

    motors = (await db.execute(select(MotorLatest).where(MotorLatest.motor_id.isnot(None)))).scalars().all()
    level_map: dict[int, str] = {}
    for mid, level in active:
        cur = level_map.get(mid)
        if cur == "crit" or (level == "crit" and cur != "crit"):
            level_map[mid] = "crit"
        elif cur is None:
            level_map[mid] = level if level in ("warn", "crit") else cur
    breaching_ids = {mid for (mid,) in breaching if mid}

    now = datetime.now(UTC)
    for row in motors:
        if motor_ids and row.motor_id not in motor_ids:
            continue
        if row.slot_at is None or now - row.slot_at > stale_after:
            row.status = "off"
        elif level_map.get(row.motor_id) == "crit":
            row.status = "crit"
        elif level_map.get(row.motor_id) == "warn" or row.motor_id in breaching_ids:
            row.status = "warn"
        else:
            row.status = "ok"
        await db.merge(MotorLatest(motor_id=row.motor_id, status=row.status))


async def write_samples(db: AsyncSession, cycle_id: int, slot_at: datetime, rows: list[dict]) -> None:
    """批量写原始样本（至少一个成功通道的电机才有行）。"""
    if not rows:
        return
    payload = []
    for r in rows:
        ca, cb, cc = r.get("current_a"), r.get("current_b"), r.get("current_c")
        vx, vy, vz = r.get("vib_x"), r.get("vib_y"), r.get("vib_z")
        has_any = any(v is not None for v in (r.get("temp"), ca, cb, cc, vx, vy, vz))
        if not has_any:
            continue
        payload.append({
            "slot_at": slot_at, "motor_id": r["motor_id"], "cycle_id": cycle_id,
            "temp": r.get("temp"), "current_a": ca, "current_b": cb, "current_c": cc,
            "vib_x": vx, "vib_y": vy, "vib_z": vz, "vib_total": vib_total_of(vx, vy, vz),
            "quality": r.get("quality", 0), "backfilled": False,
        })
    if not payload:
        return
    stmt = pg_insert(MotorSample).values(payload)
    stmt = stmt.on_conflict_do_update(
        index_elements=["motor_id", "slot_at"],
        set_={
            "cycle_id": stmt.excluded.cycle_id, "temp": stmt.excluded.temp,
            "current_a": stmt.excluded.current_a, "current_b": stmt.excluded.current_b, "current_c": stmt.excluded.current_c,
            "vib_x": stmt.excluded.vib_x, "vib_y": stmt.excluded.vib_y, "vib_z": stmt.excluded.vib_z,
            "vib_total": stmt.excluded.vib_total, "quality": stmt.excluded.quality, "backfilled": stmt.excluded.backfilled,
        },
    )
    await db.execute(stmt)


async def backfill_sample(db: AsyncSession, slot_at: datetime, motor_id: int, values: dict) -> None:
    """补采结果写回原槽位（upsert 不覆盖已有成功列的 None 语义：整体覆盖即可）。"""
    await write_samples(db, 0, slot_at, [{**values, "motor_id": motor_id}])
    stmt = (
        MotorSample.__table__.update()
        .where(MotorSample.motor_id == motor_id, MotorSample.slot_at == slot_at)
        .values(backfilled=True)
    )
    await db.execute(stmt)


# ---------------- 汇总与基线 ----------------


async def rollup_hour(db: AsyncSession, hour_at: datetime) -> int:
    """把 hour_at 这一小时的样本汇总进 sample_hourly（幂等 upsert）。"""
    hour_start = hour_at.replace(minute=0, second=0, microsecond=0)
    hour_end = hour_start + timedelta(hours=1)
    rows = (await db.execute(
        select(MotorSample).where(MotorSample.slot_at >= hour_start, MotorSample.slot_at < hour_end)
    )).scalars().all()
    if not rows:
        return 0
    motor_map = {m.id: m for m in (await db.execute(select(Motor))).scalars()}
    by_motor: dict[int, list[MotorSample]] = {}
    for r in rows:
        by_motor.setdefault(r.motor_id, []).append(r)
    count = 0
    for motor_id, samples in by_motor.items():

        def agg(field):
            vals = [float(getattr(s, field)) for s in samples if getattr(s, field) is not None]
            if not vals:
                return None, None, None
            return round(sum(vals) / len(vals), 2), min(vals), max(vals)

        t_avg, t_min, t_max = agg("temp")
        a_avg, a_min, a_max = agg_avg_current(samples)
        v_avg, v_min, v_max = agg("vib_total")
        rated = motor_map[motor_id].rated_current_a if motor_id in motor_map else None
        l_avg = round(a_avg / rated * 100, 1) if (a_avg is not None and rated) else None
        ok_count = sum(1 for s in samples if s.quality == 0)
        data = dict(
            temp_avg=t_avg, temp_min=t_min, temp_max=t_max,
            amp_avg=a_avg, amp_min=a_min, amp_max=a_max,
            vib_avg=v_avg, vib_min=v_min, vib_max=v_max,
            load_avg=l_avg, sample_count=len(samples), ok_count=ok_count,
        )
        stmt = pg_insert(SampleHourly).values(motor_id=motor_id, hour_at=hour_start, **data)
        stmt = stmt.on_conflict_do_update(
            index_elements=["motor_id", "hour_at"],
            set_={k: getattr(stmt.excluded, k) for k in data},
        )
        await db.execute(stmt)
        count += 1
    return count


def agg_avg_current(samples: list[MotorSample]):
    vals = []
    for s in samples:
        vals_of_3 = [v for v in (s.current_a, s.current_b, s.current_c) if v is not None]
        if vals_of_3:
            vals.append(sum(vals_of_3) / len(vals_of_3))
    if not vals:
        return None, None, None
    return round(sum(vals) / len(vals), 2), round(min(vals), 2), round(max(vals), 2)


async def compute_baselines(db: AsyncSession, days: int = 30) -> int:
    """近 N 天分运行状态的基线均值：按每条样本的电流判定运行状态后分组求均值。"""
    since = datetime.now(UTC) - timedelta(days=days)
    motors = (await db.execute(select(Motor))).scalars().all()
    count = 0
    for m in motors:
        rows = (await db.execute(
            select(MotorSample).where(MotorSample.motor_id == m.id, MotorSample.slot_at >= since)
        )).scalars().all()
        buckets: dict[str, dict[str, list[float]]] = {}
        for s in rows:
            avg = avg_current_of(s.current_a, s.current_b, s.current_c)
            state = operating_state_of(avg, m.off_current_max_a, m.running_current_min_a)
            if state not in ("running", "standby"):
                continue
            b = buckets.setdefault(state, {"temp": [], "current": [], "vib": []})
            if s.temp is not None:
                b["temp"].append(float(s.temp))
            if avg is not None:
                b["current"].append(avg)
            if s.vib_total is not None:
                b["vib"].append(float(s.vib_total))
        for state, metrics in buckets.items():
            for metric, vals in metrics.items():
                if not vals:
                    continue
                mean = round(sum(vals) / len(vals), 3)
                stmt = pg_insert(MotorBaseline).values(
                    motor_id=m.id, operating_state=state, metric=metric, mean=mean, sample_count=len(vals),
                    computed_at=datetime.now(UTC),
                )
                stmt = stmt.on_conflict_do_update(
                    index_elements=["motor_id", "operating_state", "metric"],
                    set_={"mean": mean, "sample_count": len(vals), "computed_at": datetime.now(UTC)},
                )
                await db.execute(stmt)
                count += 1
    return count


async def baseline_mean(db: AsyncSession, motor_id: int, state: str, metric: str) -> float | None:
    row = await db.execute(
        select(MotorBaseline.mean).where(
            MotorBaseline.motor_id == motor_id, MotorBaseline.operating_state == state, MotorBaseline.metric == metric
        )
    )
    return row.scalar_one_or_none()


# ---------------- 保留策略 ----------------


async def drop_old_partitions(months_keep: int = 6) -> list[str]:
    """DROP 保留期之外的月分区。"""
    from sqlalchemy import text

    cutoff = datetime.now(UTC) - timedelta(days=30 * months_keep)
    dropped = []
    async with get_engine().begin() as conn:
        rows = await conn.execute(text(
            "select inhrelid::regclass::text from pg_inherits where inhparent = 'motor_samples'::regclass"
        ))
        names = [r[0] for r in rows]
        for name in names:
            suffix = name.split("_")[-1]
            try:
                part_date = datetime.strptime(suffix, "YYYYMM")
            except ValueError:
                continue
            if part_date < cutoff.replace(day=1):
                await conn.execute(text(f'drop table if exists "{name}"'))
                dropped.append(name)
    if dropped:
        log.info("dropped partitions", partitions=dropped)
    return dropped


async def cleanup_old_rows(db: AsyncSession) -> None:
    from app.modules.collect.models import ReadFailure
    from app.modules.notify.models import Notification

    now = datetime.now(UTC)
    await db.execute(delete(ReadFailure).where(ReadFailure.created_at < now - timedelta(days=30)))
    await db.execute(delete(Notification).where(Notification.triggered_at < now - timedelta(days=180)))
