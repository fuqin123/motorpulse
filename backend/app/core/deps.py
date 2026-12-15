"""当前用户依赖与权限校验。"""
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import Forbidden, Unauthorized
from app.core.security import resolve_session, touch_session
from app.modules.auth.models import User

COOKIE = "mp_session"


def read_token(request: Request) -> str | None:
    return request.cookies.get(COOKIE)


async def current_user(request: Request, db: AsyncSession = Depends(get_session)) -> User:
    token = read_token(request)
    if not token:
        raise Unauthorized()
    found = await resolve_session(db, token)
    if not found:
        raise Unauthorized()
    user, sess = found
    await touch_session(db, sess)
    request.state.user = user
    request.state.session_token = token
    return user


def require(*roles: str):
    """接口级角色校验；不传角色 = 任何登录用户。"""

    async def guard(user: User = Depends(current_user)) -> User:
        if roles and user.role not in roles:
            raise Forbidden()
        return user

    return guard


def can_write_any(user: User) -> bool:
    return user.role in ("admin", "engineer")


def can_admin(user: User) -> bool:
    return user.role == "admin"
