"""通知：飞书卡片、送达记录。"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.shared.mixins import IdMixin, now_utc


class Notification(Base, IdMixin):
    __tablename__ = "notifications"

    alarm_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("alarms.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="alarm")  # alarm / escalation / test / summary
    channel: Mapped[str] = mapped_column(String(16), default="feishu")
    target_type: Mapped[str] = mapped_column(String(8), default="chat")  # chat / user
    target_id: Mapped[str] = mapped_column(String(64), default="")  # 飞书 chat_id / open_id
    target_name: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending/scheduled/sent/failed
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    feishu_message_id: Mapped[str] = mapped_column(String(128), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str | None] = mapped_column(Text)  # 卡片 JSON（mock 审计用）
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
