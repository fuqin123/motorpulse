"""采集：周期、网关统计、补采队列、召测命令、传感器健康、采集器心跳。"""
from datetime import UTC, datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, JSON, SmallInteger, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.mixins import IdMixin, TimestampMixin, now_utc


class Setting(Base):
    """运行参数（key: collect / notify）。乐观锁 version。"""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class Cycle(Base, IdMixin):
    __tablename__ = "cycles"
    __table_args__ = (UniqueConstraint("slot_at", name="uq_cycle_slot"),)

    slot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running/completed/late/aborted
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    total_sensors: Mapped[int] = mapped_column(Integer, default=0)
    ok_sensors: Mapped[int] = mapped_column(Integer, default=0)
    failed_sensors: Mapped[int] = mapped_column(Integer, default=0)
    triggered_by: Mapped[str] = mapped_column(String(16), default="schedule")  # schedule / command


class GatewayCycleStat(Base, IdMixin):
    __tablename__ = "gateway_cycle_stats"
    __table_args__ = (UniqueConstraint("cycle_id", "gateway_id", name="uq_gcs_cycle_gw"),)

    cycle_id: Mapped[int] = mapped_column(ForeignKey("cycles.id", ondelete="CASCADE"), index=True)
    gateway_id: Mapped[int] = mapped_column(ForeignKey("gateways.id"), index=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok_sensors: Mapped[int] = mapped_column(Integer, default=0)
    failed_sensors: Mapped[int] = mapped_column(Integer, default=0)
    breaker_tripped: Mapped[bool] = mapped_column(Boolean, default=False)


class Retry(Base, IdMixin):
    __tablename__ = "retries"

    cycle_id: Mapped[int] = mapped_column(ForeignKey("cycles.id", ondelete="CASCADE"), index=True)
    slot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    sensor_id: Mapped[int] = mapped_column(ForeignKey("sensors.id", ondelete="CASCADE"), index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/done/failed/expired
    last_error: Mapped[str] = mapped_column(String(255), default="")


class Command(Base, IdMixin):
    __tablename__ = "commands"

    type: Mapped[str] = mapped_column(String(16))  # poll_motor / poll_gateway / poll_sensor
    target_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)  # queued/running/done/failed
    requested_by: Mapped[str] = mapped_column(String(64), default="")
    result: Mapped[dict | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class SensorStatus(Base):
    """每传感器一行运行态。"""

    __tablename__ = "sensor_status"

    sensor_id: Mapped[int] = mapped_column(ForeignKey("sensors.id", ondelete="CASCADE"), primary_key=True)
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_type: Mapped[str | None] = mapped_column(String(32))
    last_error_msg: Mapped[str | None] = mapped_column(String(255))
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    ok_24h: Mapped[int] = mapped_column(Integer, default=0)
    fail_24h: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="ok")  # ok / degraded / down


class ReadFailure(Base, IdMixin):
    """只追加，保留 30 天。"""

    __tablename__ = "read_failures"

    cycle_id: Mapped[int] = mapped_column(BigInteger, index=True)
    sensor_id: Mapped[int] = mapped_column(ForeignKey("sensors.id", ondelete="CASCADE"), index=True)
    error_type: Mapped[str] = mapped_column(String(32))
    error_msg: Mapped[str] = mapped_column(String(255), default="")
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)


class CollectorStatus(Base):
    """单行（id=1）。"""

    __tablename__ = "collector_status"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pid: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[str] = mapped_column(String(32), default="")
    feishu_ws_connected: Mapped[bool] = mapped_column(Boolean, default=False)
    current_cycle_id: Mapped[int | None] = mapped_column(BigInteger)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


READ_ERROR_TYPES = ("connect_failed", "timeout", "no_response", "exception", "bad_value")


async def get_setting(db, key: str, default: dict) -> dict:
    row = await db.get(Setting, key)
    return row.value if row else default


async def save_setting(db, key: str, value: dict, updated_by: str = "", expect_version: int | None = None) -> None:
    from app.core.errors import Conflict

    row = await db.get(Setting, key)
    if row is None:
        row = Setting(key=key, value=value, updated_by=updated_by)
        db.add(row)
        await db.flush()
        return
    if expect_version is not None and expect_version != row.version:
        raise Conflict()
    row.value = value
    row.version += 1
    row.updated_by = updated_by
    await db.flush()
