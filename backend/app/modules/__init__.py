"""注册全部模块的 ORM 模型（供 Base.metadata / alembic 使用）。"""
from app.modules.auth.models import LoginAudit, User, UserFollow, UserSession
from app.modules.asset.models import Gateway, Line, Motor, Sensor, Zone
from app.modules.alarm.models import Alarm, AlarmRuleState, AlarmTimeline, PolicyTemplate
from app.modules.collect.models import (
    CollectorStatus,
    Command,
    Cycle,
    GatewayCycleStat,
    ReadFailure,
    Retry,
    SensorStatus,
    Setting,
)
from app.modules.series.models import MotorBaseline, MotorLatest, MotorSample, SampleHourly
from app.modules.notify.models import Notification
from app.modules.audit.models import AuditLog
