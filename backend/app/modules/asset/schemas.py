"""台账 Schema（API camelCase）。"""
from datetime import date, datetime
from typing import Any

from app.shared.schema import CamelModel


class ZoneIn(CamelModel):
    code: str
    name: str
    color: str = "#0B7285"


class ZoneOut(CamelModel):
    id: int
    code: str
    name: str
    color: str


class LineIn(CamelModel):
    zone_id: int
    code: str
    name: str


class LineOut(CamelModel):
    id: int
    zone_id: int
    code: str
    name: str


class GatewayIn(CamelModel):
    code: str
    name: str
    host: str
    port: int = 10123
    framer: str = "rtu"
    brand: str = ""
    model: str = ""
    firmware: str = ""
    enabled: bool = True


class GatewayOut(CamelModel):
    id: int
    code: str
    name: str
    host: str
    port: int
    framer: str
    brand: str
    model: str
    firmware: str
    enabled: bool
    consecutive_failures: int
    breaker_opened_at: datetime | None = None
    last_ok_at: datetime | None = None


class MotorIn(CamelModel):
    code: str
    name: str
    zone_id: int
    line_id: int
    owner_user_id: int | None = None
    power_class: str = "M"
    rated_kw: float
    rated_volt: float = 380
    rated_current_a: float
    off_current_max_a: float = 0.5
    running_current_min_a: float = 0.0
    vfd_model: str = ""
    install_date: date | None = None
    last_maint_date: date | None = None
    location: str = ""
    policy_template_id: int | None = None
    policy_override: dict[str, Any] = {}
    enabled: bool = True


class MotorOut(MotorIn):
    id: int


class SensorIn(CamelModel):
    motor_code: str = ""
    gateway_code: str = ""
    motor_id: int | None = None
    gateway_id: int | None = None
    code: str
    kind: str
    name: str = ""
    slave_id: int
    register_address: int = 0
    register_count: int = 1
    data_type: str = "u16"
    byte_order: str = "big"
    scale: float = 1.0
    unit: str = ""
    power_type: str = "ac"
    enabled: bool = True


class SensorOut(SensorIn):
    id: int


class ImportPreview(CamelModel):
    """Excel 导入预览。"""

    kind: str
    total_rows: int
    to_create: int
    to_update: int
    errors: list[str]
    sample: list[dict[str, Any]] = []
