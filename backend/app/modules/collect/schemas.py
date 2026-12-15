"""采集健康 Schema。"""
from datetime import datetime
from typing import Any

from app.shared.schema import CamelModel


class CollectSettings(CamelModel):
    period_min: int = 15
    read_timeout_s: float = 3.0
    cycle_budget_ratio: float = 0.6
    retry_backoff_min: list[int] = [1, 3, 9]
    retry_max_attempts: int = 3
    breaker_threshold: int = 5
    breaker_cooldown_s: int = 60


class CycleOut(CamelModel):
    id: int
    slot_at: datetime
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    duration_ms: int | None = None
    total_sensors: int
    ok_sensors: int
    failed_sensors: int


class GatewayStateOut(CamelModel):
    id: int
    code: str
    name: str
    host: str
    port: int
    framer: str
    enabled: bool
    consecutive_failures: int
    breaker_open: bool
    breaker_opened_at: datetime | None = None
    last_ok_at: datetime | None = None


class RetryOut(CamelModel):
    id: int
    cycle_id: int
    slot_at: datetime
    sensor_id: int
    sensor_code: str = ""
    motor_code: str = ""
    attempt: int
    next_attempt_at: datetime
    status: str
    last_error: str


class ReadFailureOut(CamelModel):
    id: int
    cycle_id: int
    sensor_id: int
    sensor_code: str = ""
    motor_code: str = ""
    error_type: str
    error_msg: str
    attempt: int
    created_at: datetime


class SensorHealthOut(CamelModel):
    sensor_id: int
    sensor_code: str = ""
    motor_code: str = ""
    gateway_code: str = ""
    last_ok_at: datetime | None = None
    last_error_type: str | None = None
    last_error_msg: str | None = None
    consecutive_failures: int
    ok_24h: int
    fail_24h: int
    status: str


class CommandOut(CamelModel):
    id: int
    type: str
    target_id: int
    status: str
    requested_by: str
    result: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class CollectorStatusOut(CamelModel):
    collector_online: bool
    last_heartbeat_at: datetime | None = None
    pid: int = 0
    version: str = ""
    feishu_ws_connected: bool = False
    current_cycle_id: int | None = None
    started_at: datetime | None = None
