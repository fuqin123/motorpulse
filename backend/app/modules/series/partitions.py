"""motor_samples 月分区管理。"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import text


def _partition_name(d: datetime) -> str:
    return f"motor_samples_{d.strftime('%Y%m')}"


def _partition_bounds(d: datetime) -> tuple[str, str]:
    start = d.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start.isoformat(), end.isoformat()


def ensure_partitions_sync(conn, months_ahead: int = 2, base: datetime | None = None) -> list[str]:
    """预建当月起 months_ahead 个月的分区（幂等）。conn 是同步 Connection（run_sync 内）。"""
    base = base or datetime.now(UTC)
    created = []
    for i in range(months_ahead + 1):
        d = (base.replace(day=1) + timedelta(days=32 * i)).replace(day=1)
        name = _partition_name(d)
        exists = conn.execute(text(
            "select 1 from pg_class where relname = :n"
        ), {"n": name}).scalar()
        if exists:
            continue
        start, end = _partition_bounds(d)
        conn.execute(text(
            f"create table if not exists \"{name}\" partition of motor_samples "
            f"for values from ('{start}') to ('{end}')"
        ))
        created.append(name)
    return created
