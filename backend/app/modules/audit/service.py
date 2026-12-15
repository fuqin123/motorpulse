"""审计写入与查询。"""
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.auth.models import User


async def write_audit(
    db: AsyncSession,
    actor: User | None,
    action: str,
    entity_type: str = "",
    entity_id: Any = None,
    before: dict | None = None,
    after: dict | None = None,
    affected_count: int = 0,
    ip: str = "",
) -> None:
    db.add(AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_name=actor.username if actor else "system",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else "",
        before=before,
        after=after,
        affected_count=affected_count,
        ip=ip,
    ))
    await db.flush()


async def write_system_audit(db: AsyncSession, action: str, entity_type: str = "", entity_id: Any = None, detail: dict | None = None) -> None:
    await write_audit(db, None, action, entity_type, entity_id, after=detail)


async def list_logs(db: AsyncSession, action: str | None = None, page: int = 1, page_size: int = 50) -> dict:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action == action)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.execute(stmt.limit(page_size).offset((page - 1) * page_size))).scalars().all()
    users = {u.id: u for u in (await db.execute(select(User))).scalars()}
    return {
        "items": [
            {
                "id": r.id, "at": r.created_at,
                "actor": users[r.actor_user_id].display_name if r.actor_user_id in users else (r.actor_name or "系统"),
                "action": r.action, "entityType": r.entity_type, "entityId": r.entity_id,
                "before": r.before, "after": r.after, "affectedCount": r.affected_count, "ip": r.ip,
            }
            for r in rows
        ],
        "total": total or 0, "page": page, "pageSize": page_size,
    }
