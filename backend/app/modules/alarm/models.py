"""告警：策略模板、告警单、时间线、规则状态。"""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.mixins import IdMixin, TimestampMixin, now_utc


class PolicyTemplate(Base, IdMixin, TimestampMixin):
    __tablename__ = "policy_templates"

    name: Mapped[str] = mapped_column(String(64), unique=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    # 电机状态类参数（与 ARCHITECTURE 9.1 对齐）
    temp_limit: Mapped[float] = mapped_column(Float, default=85)
    temp_warn_margin: Mapped[float] = mapped_column(Float, default=6)
    temp_rise_limit: Mapped[float] = mapped_column(Float, default=1.0)  # ℃/天
    current_base_factor: Mapped[float] = mapped_column(Float, default=1.0)
    overload_deviation_pct: Mapped[float] = mapped_column(Float, default=10)
    imbalance_limit_pct: Mapped[float] = mapped_column(Float, default=10)
    vib_limit: Mapped[float] = mapped_column(Float, default=4.5)
    vib_warn_ratio: Mapped[float] = mapped_column(Float, default=0.9)
    confirm_count: Mapped[int] = mapped_column(Integer, default=3)
    temp_deviation_pct: Mapped[float] = mapped_column(Float, default=8)
    current_deviation_pct: Mapped[float] = mapped_column(Float, default=10)
    vibration_deviation_pct: Mapped[float] = mapped_column(Float, default=30)
    baseline_days: Mapped[int] = mapped_column(Integer, default=30)
    offline_cycles: Mapped[int] = mapped_column(Integer, default=2)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Alarm(Base, IdMixin):
    __tablename__ = "alarms"

    code: Mapped[str] = mapped_column(String(16), unique=True)  # A-2412
    category: Mapped[str] = mapped_column(String(16))  # link / condition
    rule_type: Mapped[str] = mapped_column(String(32))
    motor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("motors.id"), index=True)
    sensor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sensors.id"))
    gateway_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("gateways.id"))
    level: Mapped[str] = mapped_column(String(8))  # crit / warn / info
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending/acknowledged/closed
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    advice: Mapped[str] = mapped_column(Text, default="")
    value: Mapped[float | None] = mapped_column(Numeric(10, 2))
    value_text: Mapped[str | None] = mapped_column(String(64))
    limit_text: Mapped[str | None] = mapped_column(String(64))
    breach_count: Mapped[int] = mapped_column(Integer, default=1)
    first_breached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    recovery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acked_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    close_reason: Mapped[str | None] = mapped_column(String(32))  # manual / auto_recovered
    resolution: Mapped[str | None] = mapped_column(Text)
    assigned_to: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    escalation_level: Mapped[int] = mapped_column(Integer, default=1)
    escalation_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suppressed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # 同一对象同一规则同时只允许一条未闭环
        Index("alarms_active_motor_uq", "motor_id", "rule_type", unique=True,
              postgresql_where=text("status <> 'closed'")),
        Index("alarms_active_sensor_uq", "sensor_id", unique=True,
              postgresql_where=text("status <> 'closed' AND sensor_id IS NOT NULL")),
        Index("alarms_active_gateway_uq", "gateway_id", unique=True,
              postgresql_where=text("status <> 'closed' AND gateway_id IS NOT NULL")),
    )


class AlarmTimeline(Base, IdMixin):
    __tablename__ = "alarm_timeline"

    alarm_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("alarms.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(32))  # triggered/confirmed/notified/acked/escalated/recovered/rebreached/reassigned/closed
    actor_user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))  # 空 = 系统
    detail: Mapped[dict | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AlarmRuleState(Base, IdMixin):
    """重启后判定状态不丢。键：电机+规则（链路类用 sensor/gateway）。"""

    __tablename__ = "alarm_rule_states"
    __table_args__ = (
        UniqueConstraint("motor_id", "rule_type", "sensor_id", "gateway_id", name="uq_rule_state"),
    )

    motor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("motors.id", ondelete="CASCADE"))
    rule_type: Mapped[str] = mapped_column(String(32))
    sensor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sensors.id", ondelete="CASCADE"))
    gateway_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("gateways.id", ondelete="CASCADE"))
    consecutive_count: Mapped[int] = mapped_column(Integer, default=0)
    recover_streak: Mapped[int] = mapped_column(Integer, default=0)  # 连续不越限次数（2 次判定恢复）
    first_breached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_value: Mapped[float | None] = mapped_column(Float)
    active_alarm_id: Mapped[int | None] = mapped_column(BigInteger)
    suppressed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 闭环后冷却期
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


# 规则清单（rule_type -> 定义）
CONDITION_RULES = {
    "temp_over": {"level": "crit", "category": "condition", "title": "温度越限",
                  "advice": "检查冷却系统运行状态、环境温度与通风条件；核实绕组测温元件；必要时降负荷运行并安排停机检查。"},
    "temp_warn": {"level": "warn", "category": "condition", "title": "温度接近上限",
                  "advice": "对比同工况历史温度，检查冷却风路/水路是否堵塞，观察温升趋势，安排计划性检查。"},
    "overload": {"level": "crit", "category": "condition", "title": "过载",
                 "advice": "核对工艺负载是否异常增大；检查变频器参数与输出电流波形；检查轴承是否卡滞。"},
    "imbalance": {"level": "warn", "category": "condition", "title": "三相不平衡",
                  "advice": "测量三相电源电压是否平衡；检查接线端子是否松动、氧化；检查变频器输出侧。"},
    "vib_over": {"level": "crit", "category": "condition", "title": "振动超标",
                 "advice": "检查轴承磨损、联轴器对中、地脚螺栓与基础；必要时做转子动平衡。"},
    "vib_rise": {"level": "warn", "category": "condition", "title": "振动上升",
                 "advice": "对比三轴分量变化，判断是轴承劣化还是基础松动；加密观察频次。"},
    "temp_rise": {"level": "warn", "category": "condition", "title": "温升速率偏高",
                  "advice": "近 24 小时温度呈持续上升趋势，检查负载与冷却系统，防止越限。"},
    "baseline_dev": {"level": "warn", "category": "condition", "title": "偏离自身基线",
                     "advice": "指标相对自身历史基线偏高，对比同组电机，检查工况变化与早期劣化迹象。"},
}

LINK_RULES = {
    "gateway_offline": {"level": "warn", "category": "link", "title": "网关离线",
                        "advice": "检查网关供电与网络；网关恢复后本告警自动闭环。"},
    "sensor_comm": {"level": "warn", "category": "link", "title": "传感器通信异常",
                    "advice": "检查传感器供电（LoRa 节点市电）与无线信号强度；网关侧查该从站是否掉线。"},
}

ADVICE = {**CONDITION_RULES, **LINK_RULES}
