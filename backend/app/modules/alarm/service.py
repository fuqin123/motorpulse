"""告警服务：策略解析、判定落地、生命周期、升级。"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequest, Forbidden, NotFound
from app.core.log import get_logger
from app.modules.alarm.models import (
    ADVICE,
    Alarm,
    AlarmRuleState,
    AlarmTimeline,
    PolicyTemplate,
)
from app.modules.alarm.rules import MotorSnapshot, Policy, avg_current, evaluate_condition_rules
from app.modules.asset.models import Motor
from app.modules.auth.models import User

log = get_logger("alarm")

RECOVERY_STREAK = 2
RETRIGGER_COOLDOWN_MIN = 30


# ---------------- 策略解析 ----------------


async def resolve_policy(db: AsyncSession, motor: Motor) -> Policy:
    """继承链：电机模板 → 产线 → 区域 → 默认模板；policy_override 字段覆盖。"""
    template = None
    if motor.policy_template_id:
        template = await db.get(PolicyTemplate, motor.policy_template_id)
    if template is None:
        from app.modules.asset.models import Line, Zone

        line = await db.get(Line, motor.line_id)
        if line and line.policy_template_id:
            template = await db.get(PolicyTemplate, line.policy_template_id)
        if template is None:
            zone = await db.get(Zone, motor.zone_id)
            if zone and zone.policy_template_id:
                template = await db.get(PolicyTemplate, zone.policy_template_id)
    if template is None:
        template = (await db.execute(select(PolicyTemplate).where(PolicyTemplate.is_default.is_(True)))).scalars().first()
    if template is None:
        template = PolicyTemplate()  # 代码内默认值兜底

    data = {c.name: getattr(template, c.name) for c in PolicyTemplate.__table__.columns if c.name in Policy.__dataclass_fields__}
    policy = Policy(**data)
    override = motor.policy_override or {}
    for k, v in override.items():
        if k in Policy.__dataclass_fields__ and v is not None:
            setattr(policy, k, v)
    return policy


# ---------------- 判定状态 ----------------


async def get_rule_state(db: AsyncSession, rule_type: str, motor_id: int | None = None, sensor_id: int | None = None, gateway_id: int | None = None) -> AlarmRuleState:
    row = (await db.execute(
        select(AlarmRuleState).where(
            AlarmRuleState.rule_type == rule_type,
            AlarmRuleState.motor_id == motor_id,
            AlarmRuleState.sensor_id == sensor_id,
            AlarmRuleState.gateway_id == gateway_id,
        )
    )).scalar_one_or_none()
    if row is None:
        row = AlarmRuleState(rule_type=rule_type, motor_id=motor_id, sensor_id=sensor_id, gateway_id=gateway_id)
        db.add(row)
        await db.flush()
    return row


def next_alarm_code(seq: int) -> str:
    return f"A-{2400 + seq}"


async def create_alarm(
    db: AsyncSession,
    *, rule_type: str, level: str, title: str, description: str,
    motor_id: int | None = None, sensor_id: int | None = None, gateway_id: int | None = None,
    value: float | None = None, value_text: str | None = None, limit_text: str | None = None,
    breach_count: int = 1, first_breached_at: datetime | None = None, state: AlarmRuleState | None = None,
) -> Alarm:
    now = datetime.now(UTC)
    alarm = Alarm(
        code="PENDING",
        category="link" if rule_type in ("gateway_offline", "sensor_comm") else "condition",
        rule_type=rule_type, motor_id=motor_id, sensor_id=sensor_id, gateway_id=gateway_id,
        level=level, status="pending",
        title=title, description=description, advice=ADVICE.get(rule_type, {}).get("advice", ""),
        value=value, value_text=value_text, limit_text=limit_text,
        breach_count=breach_count,
        first_breached_at=first_breached_at or now,
        triggered_at=now,
    )
    db.add(alarm)
    await db.flush()
    alarm.code = next_alarm_code(alarm.id)
    await db.flush()
    db.add(AlarmTimeline(alarm_id=alarm.id, event="triggered", detail={"ruleType": rule_type}))
    db.add(AlarmTimeline(alarm_id=alarm.id, event="confirmed", detail={"count": breach_count}))
    if state is not None:
        state.active_alarm_id = alarm.id
    # 升级链时限
    from app.modules.notify.service import get_escalation_deadline

    alarm.escalation_due_at = await get_escalation_deadline(db, level, 1, now)
    await db.flush()
    # 通知入队（级别开关/静默时段在 notify 服务里处理）
    from app.modules.notify.service import enqueue_alarm_notifications

    await enqueue_alarm_notifications(db, alarm)
    log.info("alarm created", code=alarm.code, rule=rule_type, level=level, motor=motor_id, sensor=sensor_id, gateway=gateway_id)
    return alarm


async def recover_alarm(db: AsyncSession, state: AlarmRuleState, alarm: Alarm, actor: int | None = None) -> None:
    """数值恢复：按级别/类别决定自动闭环或仅标记恢复。"""
    now = datetime.now(UTC)
    alarm.recovery_at = now
    db.add(AlarmTimeline(alarm_id=alarm.id, event="recovered", detail={"auto": True}))
    auto_close = (
        alarm.category == "link"
        or (alarm.level == "warn" and alarm.assigned_to is None and alarm.acked_by is None)
    )
    if auto_close:
        await close_alarm_system(db, alarm, "auto_recovered")
    if state is not None:
        state.active_alarm_id = None
        state.recover_streak = 0
    await db.flush()


async def close_alarm_system(db: AsyncSession, alarm: Alarm, reason: str = "auto_recovered") -> None:
    now = datetime.now(UTC)
    alarm.status = "closed"
    alarm.closed_at = now
    alarm.close_reason = reason
    db.add(AlarmTimeline(alarm_id=alarm.id, event="closed", detail={"reason": reason}))
    # 冷却期：同一规则 30 分钟内不重复建单
    await _apply_cooldown(db, alarm)
    await db.flush()


async def _apply_cooldown(db: AsyncSession, alarm: Alarm) -> None:
    now = datetime.now(UTC)
    until = now + timedelta(minutes=RETRIGGER_COOLDOWN_MIN)
    states = (await db.execute(
        select(AlarmRuleState).where(
            AlarmRuleState.rule_type == alarm.rule_type,
            AlarmRuleState.motor_id == alarm.motor_id,
            AlarmRuleState.sensor_id == alarm.sensor_id,
            AlarmRuleState.gateway_id == alarm.gateway_id,
        )
    )).scalars().all()
    for st in states:
        st.suppressed_until = until
        st.updated_at = now


async def evaluate_motor(db: AsyncSession, motor: Motor, policy: Policy, snapshot: MotorSnapshot, now: datetime) -> None:
    """每个周期收尾后对该电机的全部状态类规则做判定。"""
    outcomes = evaluate_condition_rules(snapshot, policy)
    confirm = policy.confirm_count
    for outcome in outcomes:
        state = await get_rule_state(db, outcome.rule_type, motor_id=motor.id)
        await _note_with_confirm(db, outcome=outcome, motor=motor, state=state, confirm=confirm, now=now)


async def _note_with_confirm(db: AsyncSession, *, outcome, motor: Motor, state: AlarmRuleState, confirm: int, now: datetime) -> None:
    if outcome.breaching:
        state.consecutive_count += 1
        state.recover_streak = 0
        state.last_value = outcome.value
        if state.first_breached_at is None:
            state.first_breached_at = now
        if state.active_alarm_id:
            alarm = await db.get(Alarm, state.active_alarm_id)
            if alarm and alarm.status != "closed":
                alarm.breach_count += 1
                alarm.value = outcome.value
                alarm.value_text = outcome.value_text
                if alarm.level != outcome.level:
                    alarm.level = outcome.level
                    db.add(AlarmTimeline(alarm_id=alarm.id, event="escalated", detail={"level": outcome.level, "reason": "value_changed"}))
                db.add(AlarmTimeline(alarm_id=alarm.id, event="rebreached", detail={"count": alarm.breach_count, "value": outcome.value_text}))
        elif state.consecutive_count >= confirm and (state.suppressed_until is None or now > state.suppressed_until):
            await create_alarm(
                db, rule_type=outcome.rule_type, level=outcome.level, title=outcome.title,
                description=f"{motor.code} {motor.name}：{outcome.title}（连续 {state.consecutive_count} 个周期越限）",
                motor_id=motor.id, value=outcome.value, value_text=outcome.value_text,
                limit_text=outcome.limit_text, breach_count=state.consecutive_count,
                first_breached_at=state.first_breached_at, state=state,
            )
    else:
        state.recover_streak += 1
        if state.consecutive_count > 0:
            state.consecutive_count = 0
            state.first_breached_at = None
        if state.active_alarm_id and state.recover_streak >= RECOVERY_STREAK:
            alarm = await db.get(Alarm, state.active_alarm_id)
            if alarm and alarm.status != "closed":
                await recover_alarm(db, state, alarm)
            else:
                state.active_alarm_id = None
    state.updated_at = now


# ---------------- 链路类 ----------------


async def note_gateway_cycle(db: AsyncSession, gateway_id: int, connected: bool, gateway_name: str, now: datetime) -> None:
    state = await get_rule_state(db, "gateway_offline", gateway_id=gateway_id)
    if connected:
        state.recover_streak += 1
        state.consecutive_count = 0
        if state.active_alarm_id and state.recover_streak >= RECOVERY_STREAK:
            alarm = await db.get(Alarm, state.active_alarm_id)
            if alarm and alarm.status != "closed":
                await recover_alarm(db, state, alarm)
            else:
                state.active_alarm_id = None
    else:
        state.consecutive_count += 1
        state.recover_streak = 0
        if state.consecutive_count >= 2 and not state.active_alarm_id:
            await create_alarm(
                db, rule_type="gateway_offline", level="warn", title="网关离线",
                description=f"{gateway_name}：连续 {state.consecutive_count} 个周期无法连接",
                gateway_id=gateway_id, breach_count=state.consecutive_count, state=state,
            )
    state.updated_at = now


async def note_sensor_cycle(db: AsyncSession, sensor_id: int, motor: Motor | None, sensor_code: str, failed: bool, gateway_online: bool, now: datetime) -> None:
    """网关在线但传感器连续 3 个周期读取失败 → 告警。"""
    state = await get_rule_state(db, "sensor_comm", motor_id=motor.id if motor else None, sensor_id=sensor_id)
    if not failed:
        state.recover_streak += 1
        state.consecutive_count = 0
        if state.active_alarm_id and state.recover_streak >= RECOVERY_STREAK:
            alarm = await db.get(Alarm, state.active_alarm_id)
            if alarm and alarm.status != "closed":
                await recover_alarm(db, state, alarm)
            else:
                state.active_alarm_id = None
    elif gateway_online:
        state.consecutive_count += 1
        state.recover_streak = 0
        if state.consecutive_count >= 3 and not state.active_alarm_id:
            desc = f"{sensor_code}：连续 {state.consecutive_count} 个周期读取失败"
            if motor:
                desc = f"{motor.code} {motor.name} 的{desc}"
            await create_alarm(
                db, rule_type="sensor_comm", level="warn", title="传感器通信异常",
                description=desc, motor_id=motor.id if motor else None, sensor_id=sensor_id,
                breach_count=state.consecutive_count, state=state,
            )
    # 网关离线期间的失败不单独建单（去重规则）
    state.updated_at = now


# ---------------- 人工操作 ----------------


async def ack(db: AsyncSession, alarm_id: int, user: User) -> Alarm:
    alarm = await db.get(Alarm, alarm_id)
    if not alarm:
        raise NotFound("告警不存在")
    if alarm.status == "closed":
        raise BadRequest("告警已闭环")
    alarm.status = "acknowledged"
    alarm.acked_at = datetime.now(UTC)
    alarm.acked_by = user.id
    if alarm.assigned_to is None:
        alarm.assigned_to = user.id
    db.add(AlarmTimeline(alarm_id=alarm.id, event="acked", actor_user_id=user.id))
    await db.flush()
    return alarm


async def close(db: AsyncSession, alarm_id: int, user: User, resolution: str) -> Alarm:
    if not resolution or not resolution.strip():
        raise BadRequest("闭环必须填写处理措施")
    alarm = await db.get(Alarm, alarm_id)
    if not alarm:
        raise NotFound("告警不存在")
    if alarm.status == "closed":
        raise BadRequest("告警已闭环")
    now = datetime.now(UTC)
    alarm.status = "closed"
    alarm.closed_at = now
    alarm.closed_by = user.id
    alarm.close_reason = "manual"
    alarm.resolution = resolution.strip()
    db.add(AlarmTimeline(alarm_id=alarm.id, event="closed", actor_user_id=user.id, detail={"resolution": resolution.strip()[:200]}))
    await _apply_cooldown(db, alarm)
    # 清理规则状态引用
    states = (await db.execute(
        select(AlarmRuleState).where(AlarmRuleState.active_alarm_id == alarm.id)
    )).scalars().all()
    for st in states:
        st.active_alarm_id = None
        st.consecutive_count = 0
        st.first_breached_at = None
    await db.flush()
    return alarm


async def reassign(db: AsyncSession, alarm_id: int, user: User, target_user_id: int) -> Alarm:
    alarm = await db.get(Alarm, alarm_id)
    if not alarm:
        raise NotFound("告警不存在")
    target = await db.get(User, target_user_id)
    if not target:
        raise NotFound("目标用户不存在")
    alarm.assigned_to = target_user_id
    db.add(AlarmTimeline(alarm_id=alarm.id, event="reassigned", actor_user_id=user.id, detail={"to": target.username}))
    await db.flush()
    return alarm


async def escalate_if_due(db: AsyncSession, now: datetime) -> int:
    """超时未认领 → 升级。返回升级条数。"""
    from app.modules.notify.service import enqueue_escalation_notifications, get_escalation_deadline

    rows = (await db.execute(
        select(Alarm).where(Alarm.status == "pending", Alarm.escalation_due_at.is_not(None), Alarm.escalation_due_at < now)
    )).scalars().all()
    count = 0
    for alarm in rows:
        alarm.escalation_level += 1
        alarm.escalation_due_at = await get_escalation_deadline(db, alarm.level, alarm.escalation_level, now)
        db.add(AlarmTimeline(alarm_id=alarm.id, event="escalated", detail={"level": alarm.escalation_level}))
        await enqueue_escalation_notifications(db, alarm)
        count += 1
    return count
