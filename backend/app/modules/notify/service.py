"""通知业务：入队、静默时段、级别开关、派发、升级链、测试发送。"""
import json
from datetime import UTC, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.log import get_logger
from app.modules.collect.models import get_setting
from app.modules.notify.feishu import build_alarm_card, send_card
from app.modules.notify.models import Notification

log = get_logger("notify")

DEFAULT_NOTIFY = {
    "switches": {"crit": True, "warn": True, "info": False},
    "silent": {"enabled": True, "start": "17:30", "end": "08:30"},
    "groupChatId": "mock-group-chat",
    "groupChatName": "设备运维告警群",
    "levels": [
        {"level": 1, "target": "owner", "minutesCrit": 5, "minutesWarn": 30},
        {"level": 2, "target": "user:li", "minutesCrit": 30, "minutesWarn": 120},
        {"level": 3, "target": "user:admin", "minutesCrit": 120, "minutesWarn": 240},
    ],
}

MAX_SEND_RETRIES = 10


def validate_notify_settings(data: dict) -> dict:
    merged = json.loads(json.dumps(DEFAULT_NOTIFY))
    merged.update({k: v for k, v in data.items() if k in merged})
    return merged


def in_silent_window(notify_cfg: dict, now: datetime | None = None) -> bool:
    """静默时段（本地时区，支持跨天，如 17:30–08:30）。"""
    silent = notify_cfg.get("silent", {})
    if not silent.get("enabled"):
        return False
    tz = ZoneInfo(get_settings().tz)
    now = now or datetime.now(UTC)
    local = now.astimezone(tz).time()
    start = _parse_hhmm(silent.get("start", "17:30"))
    end = _parse_hhmm(silent.get("end", "08:30"))
    if start == end:
        return False
    if start < end:
        return start <= local < end
    return local >= start or local < end


def silent_end_at(notify_cfg: dict, now: datetime | None = None) -> datetime:
    tz = ZoneInfo(get_settings().tz)
    now = now or datetime.now(UTC)
    end = _parse_hhmm(notify_cfg.get("silent", {}).get("end", "08:30"))
    local = now.astimezone(tz)
    candidate = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate.astimezone(UTC)


def _parse_hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def _in_silent_with_end(notify_cfg: dict, now: datetime | None = None) -> tuple[bool, datetime | None]:
    if in_silent_window(notify_cfg, now):
        return True, silent_end_at(notify_cfg, now)
    return False, None


async def enqueue_alarm_notifications(db: AsyncSession, alarm) -> None:
    """告警创建 → 值班群 + 负责人私聊（级别开关 / 静默时段处理）。"""
    cfg = await get_setting(db, "notify", DEFAULT_NOTIFY)
    cfg = validate_notify_settings(cfg)
    switches = cfg.get("switches", {})
    if not switches.get(alarm.level, True):
        log.info("notify skipped by switch", alarm=alarm.code, level=alarm.level)
        return
    silent, until = _in_silent_with_end(cfg)
    if silent and alarm.level != "crit":
        log.info("notify scheduled after silent window", alarm=alarm.code, until=until.isoformat())
        # 预警在静默结束发一条（summary 机制合并发送）
        db.add(Notification(
            alarm_id=alarm.id, kind="summary", target_type="chat", target_id=cfg["groupChatId"],
            target_name=cfg.get("groupChatName", ""), status="scheduled",
        ))
        return

    card = build_alarm_card(_alarm_card_payload(db, alarm), get_settings().public_base_url)
    content = json.dumps(card, ensure_ascii=False)
    # 值班群
    db.add(Notification(
        alarm_id=alarm.id, kind="alarm", target_type="chat", target_id=cfg["groupChatId"],
        target_name=cfg.get("groupChatName", ""), status="pending", content=content,
    ))
    # 负责人私聊（已绑定飞书才发）
    owner = None
    if alarm.motor_id:
        from app.modules.asset.models import Motor

        motor = await db.get(Motor, alarm.motor_id)
        if motor and motor.owner_user_id:
            from app.modules.auth.models import User

            owner = await db.get(User, motor.owner_user_id)
    if owner and owner.feishu_open_id:
        db.add(Notification(
            alarm_id=alarm.id, kind="alarm", target_type="user", target_id=owner.feishu_open_id,
            target_name=owner.display_name, status="pending", content=content,
        ))
    await db.flush()


def _alarm_card_payload(db: AsyncSession, alarm) -> dict:
    from sqlalchemy import select as _sel

    from app.modules.asset.models import Motor
    from app.modules.auth.models import User

    motor = db.scalar(_sel(Motor).where(Motor.id == alarm.motor_id)) if alarm.motor_id else None
    owner = None
    if motor and motor.owner_user_id:
        owner = db.scalar(_sel(User).where(User.id == motor.owner_user_id))
    return {
        "id": alarm.id, "code": alarm.code, "level": alarm.level, "title": alarm.title,
        "valueText": alarm.value_text, "limitText": alarm.limit_text, "advice": alarm.advice,
        "breachCount": alarm.breach_count,
        "triggeredAt": alarm.triggered_at.astimezone(ZoneInfo(get_settings().tz)).strftime("%m-%d %H:%M"),
        "motorCode": motor.code if motor else None,
        "gatewayCode": None,
        "ownerName": owner.display_name if owner else None,
    }


async def enqueue_escalation_notifications(db: AsyncSession, alarm) -> None:
    """升级通知：发给升级链对应层级的对象。"""
    cfg = validate_notify_settings(await get_setting(db, "notify", DEFAULT_NOTIFY))
    levels = cfg.get("levels", [])
    target_spec = None
    for lv in levels:
        if lv.get("level") == alarm.escalation_level:
            target_spec = lv
            break
    if not target_spec:
        return
    card = build_alarm_card(_alarm_card_payload(db, alarm), get_settings().public_base_url)
    content = json.dumps(card, ensure_ascii=False)
    target = str(target_spec.get("target", ""))
    if target == "owner" and alarm.motor_id:
        from app.modules.asset.models import Motor
        from app.modules.auth.models import User

        motor = await db.get(Motor, alarm.motor_id)
        if motor and motor.owner_user_id:
            owner = await db.get(User, motor.owner_user_id)
            if owner and owner.feishu_open_id:
                db.add(Notification(alarm_id=alarm.id, kind="escalation", target_type="user",
                                    target_id=owner.feishu_open_id, target_name=owner.display_name,
                                    status="pending", content=content))
    elif target.startswith("user:"):
        username = target.split(":", 1)[1]
        user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if user and user.feishu_open_id:
            db.add(Notification(alarm_id=alarm.id, kind="escalation", target_type="user",
                                target_id=user.feishu_open_id, target_name=user.display_name,
                                status="pending", content=content))
        else:
            db.add(Notification(alarm_id=alarm.id, kind="escalation", target_type="chat",
                                target_id=cfg["groupChatId"], target_name=cfg.get("groupChatName", ""),
                                status="pending", content=content))
    await db.flush()


async def get_escalation_deadline(db: AsyncSession, level: str, escalation_level: int, now: datetime) -> datetime | None:
    cfg = validate_notify_settings(await get_setting(db, "notify", DEFAULT_NOTIFY))
    for lv in cfg.get("levels", []):
        if lv.get("level") == escalation_level:
            minutes = lv.get("minutesCrit", 30) if level == "crit" else lv.get("minutesWarn", 120)
            deadline = now + timedelta(minutes=minutes)
            # 静默时段顺延到时段结束
            silent, until = _in_silent_with_end(cfg, deadline)
            if silent:
                deadline = until
            return deadline
    return None


async def dispatch_pending(db: AsyncSession, limit: int = 30) -> int:
    """派发待发通知；失败退避重发，最多 10 次。"""
    now = datetime.now(UTC)
    rows = (await db.execute(
        select(Notification).where(
            Notification.status == "pending",
            Notification.triggered_at <= now,
        ).order_by(Notification.triggered_at).limit(limit)
    )).scalars().all()
    sent = 0
    for n in rows:
        card = json.loads(n.content) if n.content else {"header": {"title": {"tag": "plain_text", "content": "MotorPulse 测试"}}}
        ok, msg_id, error = await send_card(n.target_type, n.target_id, card)
        n.sent_at = now
        if ok:
            n.status = "sent"
            n.feishu_message_id = msg_id
            n.error = ""
            sent += 1
        else:
            n.retry_count += 1
            if n.retry_count >= MAX_SEND_RETRIES:
                n.status = "failed"
            n.error = error
    await db.flush()
    return sent


async def send_silent_summaries(db: AsyncSession) -> int:
    """静默结束 → 把 scheduled 摘要合并成一条发送。"""
    cfg = validate_notify_settings(await get_setting(db, "notify", DEFAULT_NOTIFY))
    silent, _ = _in_silent_with_end(cfg)
    if silent:
        return 0
    rows = (await db.execute(
        select(Notification).where(Notification.status == "scheduled", Notification.kind == "summary")
    )).scalars().all()
    if not rows:
        return 0
    alarm_ids = [r.alarm_id for r in rows if r.alarm_id]
    titles = []
    if alarm_ids:
        from app.modules.alarm.models import Alarm

        alarms = (await db.execute(select(Alarm).where(Alarm.id.in_(alarm_ids)))).scalars().all()
        titles = [f"[{a.code}] {a.title}" for a in alarms]
    content = json.dumps({"msg_type": "text", "content": {"text": "静默时段汇总：\n" + "\n".join(titles[:20])}}, ensure_ascii=False)
    ok, msg_id, error = await send_card("chat", cfg["groupChatId"], {"summary": titles[:20]})
    for r in rows:
        r.status = "sent" if ok else "failed"
        r.sent_at = datetime.now(UTC)
        r.feishu_message_id = msg_id
        r.error = error
    await db.flush()
    return 1


async def send_test(db: AsyncSession, user) -> tuple[bool, str]:
    """给指定用户发测试消息。"""
    if not user.feishu_open_id:
        return False, "该账号未绑定飞书 open_id"
    card = {"header": {"title": {"tag": "plain_text", "content": "MotorPulse 测试消息"},
                       "template": "blue"},
            "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": f"你好，{user.display_name}。这是一条测试通知。"}}]}
    ok, msg_id, error = await send_card("user", user.feishu_open_id, card)
    db.add(Notification(kind="test", target_type="user", target_id=user.feishu_open_id,
                        target_name=user.display_name, status="sent" if ok else "failed",
                        feishu_message_id=msg_id, error=error, sent_at=datetime.now(UTC)))
    return ok, error or msg_id


async def send_test_group(db: AsyncSession) -> tuple[bool, str]:
    cfg = validate_notify_settings(await get_setting(db, "notify", DEFAULT_NOTIFY))
    card = {"header": {"title": {"tag": "plain_text", "content": "MotorPulse 通知通道测试"}, "template": "blue"},
            "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": "这是一条通道测试消息。"}}]}
    ok, msg_id, error = await send_card("chat", cfg["groupChatId"], card)
    db.add(Notification(kind="test", target_type="chat", target_id=cfg["groupChatId"],
                        target_name=cfg.get("groupChatName", ""), status="sent" if ok else "failed",
                        feishu_message_id=msg_id, error=error, sent_at=datetime.now(UTC)))
    return ok, error or msg_id
