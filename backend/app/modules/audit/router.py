"""审计日志接口（admin）。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require
from app.modules.audit.service import list_logs
from app.modules.auth.models import User

router = APIRouter(tags=["audit"])


@router.get("/audit-logs")
async def get_audit_logs(
    action: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    _: User = Depends(require("admin")),
    db: AsyncSession = Depends(get_session),
):
    return await list_logs(db, action, page, page_size)
