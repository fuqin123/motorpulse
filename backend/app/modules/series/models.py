"""时序数据：原始样本（按月分区）、最新快照、小时汇总、基线。

motor_samples 由 alembic 迁移用原生 SQL 创建（分区表），此处模型仅映射列用于读写。
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, SmallInteger, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.mixins import now_utc


class MotorSample(Base):
    """分区表（迁移中原生 SQL 创建）：只用于查询映射，写入走 Core insert（id 由 identity 生成）。"""

    __tablename__ = "motor_samples"
    __table_args__ = (UniqueConstraint("motor_id", "slot_at", name="uq_sample_motor_slot"),)

    slot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    motor_id: Mapped[int] = mapped_column(Integer, index=True)
    cycle_id: Mapped[int | None] = mapped_column(BigInteger)
    temp: Mapped[float | None] = mapped_column(Float)
    current_a: Mapped[float | None] = mapped_column(Float)
    current_b: Mapped[float | None] = mapped_column(Float)
    current_c: Mapped[float | None] = mapped_column(Float)
    vib_x: Mapped[float | None] = mapped_column(Float)
    vib_y: Mapped[float | None] = mapped_column(Float)
    vib_z: Mapped[float | None] = mapped_column(Float)
    vib_total: Mapped[float | None] = mapped_column(Float)
    quality: Mapped[int] = mapped_column(SmallInteger, default=0)  # 0 完整 / 1 部分缺失
    backfilled: Mapped[bool] = mapped_column(Boolean, default=False)


class MotorLatest(Base):
    """每台电机一行快照（约 100 行），列表/矩阵/总览只读这张表。"""

    __tablename__ = "motor_latest"

    motor_id: Mapped[int] = mapped_column(Integer, ForeignKey("motors.id", ondelete="CASCADE"), primary_key=True)
    slot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    temp: Mapped[float | None] = mapped_column(Float)
    current_a: Mapped[float | None] = mapped_column(Float)
    current_b: Mapped[float | None] = mapped_column(Float)
    current_c: Mapped[float | None] = mapped_column(Float)
    avg_current: Mapped[float | None] = mapped_column(Float)
    load_pct: Mapped[float | None] = mapped_column(Float)
    imbalance_pct: Mapped[float | None] = mapped_column(Float)
    vib_x: Mapped[float | None] = mapped_column(Float)
    vib_y: Mapped[float | None] = mapped_column(Float)
    vib_z: Mapped[float | None] = mapped_column(Float)
    vib_total: Mapped[float | None] = mapped_column(Float)
    operating_state: Mapped[str] = mapped_column(String(16), default="off")  # off/standby/running
    status: Mapped[str] = mapped_column(String(8), default="off")  # ok/warn/crit/off
    quality: Mapped[int] = mapped_column(SmallInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class SampleHourly(Base):
    __tablename__ = "sample_hourly"
    __table_args__ = (UniqueConstraint("motor_id", "hour_at", name="uq_hourly_motor_hour"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    motor_id: Mapped[int] = mapped_column(Integer, ForeignKey("motors.id", ondelete="CASCADE"), index=True)
    hour_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    temp_avg: Mapped[float | None] = mapped_column(Float)
    temp_min: Mapped[float | None] = mapped_column(Float)
    temp_max: Mapped[float | None] = mapped_column(Float)
    amp_avg: Mapped[float | None] = mapped_column(Float)
    amp_min: Mapped[float | None] = mapped_column(Float)
    amp_max: Mapped[float | None] = mapped_column(Float)
    vib_avg: Mapped[float | None] = mapped_column(Float)
    vib_min: Mapped[float | None] = mapped_column(Float)
    vib_max: Mapped[float | None] = mapped_column(Float)
    load_avg: Mapped[float | None] = mapped_column(Float)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    ok_count: Mapped[int] = mapped_column(Integer, default=0)


class MotorBaseline(Base):
    """分运行状态的指标基线（近 N 天均值），每日重算。"""

    __tablename__ = "motor_baselines"
    __table_args__ = (UniqueConstraint("motor_id", "operating_state", "metric", name="uq_baseline_motor_state_metric"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    motor_id: Mapped[int] = mapped_column(Integer, ForeignKey("motors.id", ondelete="CASCADE"), index=True)
    operating_state: Mapped[str] = mapped_column(String(16))
    metric: Mapped[str] = mapped_column(String(16))  # temp / current / vib
    mean: Mapped[float] = mapped_column(Float)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
