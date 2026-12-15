"""台账：区域 / 产线 / 网关 / 电机 / 传感器。"""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.mixins import IdMixin, TimestampMixin


class Zone(Base, IdMixin, TimestampMixin):
    __tablename__ = "zones"

    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    color: Mapped[str] = mapped_column(String(16), default="#0B7285")
    policy_template_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("policy_templates.id"), default=None)


class Line(Base, IdMixin, TimestampMixin):
    __tablename__ = "lines"

    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    policy_template_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("policy_templates.id"), default=None)


class Gateway(Base, IdMixin, TimestampMixin):
    __tablename__ = "gateways"

    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    host: Mapped[str] = mapped_column(String(64))
    port: Mapped[int] = mapped_column(Integer, default=10123)
    framer: Mapped[str] = mapped_column(String(8), default="rtu")  # rtu / tcp
    brand: Mapped[str] = mapped_column(String(64), default="")
    model: Mapped[str] = mapped_column(String(64), default="")
    firmware: Mapped[str] = mapped_column(String(32), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # 运行态（collector 维护）
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    breaker_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class Motor(Base, IdMixin, TimestampMixin):
    __tablename__ = "motors"

    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # M-001
    name: Mapped[str] = mapped_column(String(128))
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"), index=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id"), index=True)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None, index=True)
    power_class: Mapped[str] = mapped_column(String(4), default="M")  # H / M / L
    rated_kw: Mapped[float] = mapped_column(Float)
    rated_volt: Mapped[float] = mapped_column(Float, default=380)
    rated_current_a: Mapped[float] = mapped_column(Float)
    off_current_max_a: Mapped[float] = mapped_column(Float, default=0.5)
    running_current_min_a: Mapped[float] = mapped_column(Float, default=0.0)
    vfd_model: Mapped[str] = mapped_column(String(64), default="")
    install_date: Mapped[date | None] = mapped_column(Date, default=None)
    last_maint_date: Mapped[date | None] = mapped_column(Date, default=None)
    location: Mapped[str] = mapped_column(String(128), default="")
    policy_template_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("policy_templates.id"), default=None)
    policy_override: Mapped[dict] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Sensor(Base, IdMixin, TimestampMixin):
    __tablename__ = "sensors"
    __table_args__ = (UniqueConstraint("motor_id", "kind", name="uq_sensor_motor_kind"),)

    motor_id: Mapped[int] = mapped_column(ForeignKey("motors.id", ondelete="CASCADE"), index=True)
    gateway_id: Mapped[int] = mapped_column(ForeignKey("gateways.id"), index=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)  # T-M-001-01
    kind: Mapped[str] = mapped_column(String(16))  # temperature / current / vibration
    name: Mapped[str] = mapped_column(String(128), default="")
    slave_id: Mapped[int] = mapped_column(Integer)  # 1-247
    register_address: Mapped[int] = mapped_column(Integer)  # 0-65535
    register_count: Mapped[int] = mapped_column(Integer, default=1)  # 1-16
    data_type: Mapped[str] = mapped_column(String(16), default="u16")
    byte_order: Mapped[str] = mapped_column(String(16), default="big")
    scale: Mapped[float] = mapped_column(Float, default=1.0)
    unit: Mapped[str] = mapped_column(String(16), default="")
    power_type: Mapped[str] = mapped_column(String(16), default="ac")  # ac/battery
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
