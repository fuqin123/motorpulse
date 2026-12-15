"""密码哈希（argon2id）、会话令牌、登录限速。"""
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from pwdlib import PasswordHash
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import BadRequest, Unauthorized
from app.modules.auth.models import LoginAudit, User, UserSession

_hasher = PasswordHash.recommended()


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _hasher.verify(plain, hashed)
    except Exception:
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


async def create_session(db: AsyncSession, user: User, ip: str = "", user_agent: str = "") -> str:
    """创建服务端会话，返回明文令牌（库里只存哈希）。"""
    cfg = get_settings()
    token = new_token()
    now = datetime.now(UTC)
    sess = UserSession(
        token_hash=sha256_hex(token),
        user_id=user.id,
        expires_at=now + timedelta(days=cfg.session_max_days),
        last_seen_at=now,
        ip=ip,
        user_agent=user_agent,
    )
    db.add(sess)
    await db.flush()
    return token


async def resolve_session(db: AsyncSession, token: str) -> tuple[User, UserSession] | None:
    """校验令牌：存在、未过期、空闲未超时、账号启用。"""
    cfg = get_settings()
    now = datetime.now(UTC)
    row = await db.execute(
        select(UserSession, User).join(User, User.id == UserSession.user_id).where(UserSession.token_hash == sha256_hex(token))
    )
    found = row.first()
    if not found:
        return None
    sess, user = found
    if sess.expires_at < now or user.status != "active":
        return None
    if now - sess.last_seen_at > timedelta(hours=cfg.session_idle_hours):
        return None
    return user, sess


async def touch_session(db: AsyncSession, sess: UserSession) -> None:
    sess.last_seen_at = datetime.now(UTC)
    await db.flush()


async def destroy_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(UserSession).where(UserSession.token_hash == sha256_hex(token)))


async def check_login_throttle(db: AsyncSession, username: str, ip: str) -> None:
    """同一账号+IP 连续失败 5 次锁定 5 分钟。"""
    cfg = get_settings()
    since = datetime.now(UTC) - timedelta(minutes=cfg.login_lock_minutes)
    rows = await db.execute(
        select(LoginAudit)
        .where(LoginAudit.username == username, LoginAudit.ip == ip, LoginAudit.created_at >= since)
        .order_by(LoginAudit.created_at.desc())
        .limit(cfg.login_max_failures)
    )
    recent = rows.scalars().all()
    if len(recent) < cfg.login_max_failures:
        return
    if all(not r.success for r in recent):
        raise BadRequest("失败次数过多，账号已临时锁定，请 5 分钟后再试")


async def count_login_failures(db: AsyncSession, username: str, ip: str) -> int:
    cfg = get_settings()
    since = datetime.now(UTC) - timedelta(minutes=cfg.login_lock_minutes)
    total = await db.scalar(
        select(func.count())
        .select_from(LoginAudit)
        .where(
            LoginAudit.username == username,
            LoginAudit.ip == ip,
            LoginAudit.created_at >= since,
            LoginAudit.success.is_(False),
        )
    )
    return int(total or 0)


async def add_login_audit(db: AsyncSession, user_id: int | None, username: str, success: bool, reason: str, ip: str, ua: str) -> None:
    db.add(LoginAudit(user_id=user_id, username=username, success=success, reason=reason, ip=ip, user_agent=ua))
    await db.flush()


async def purge_expired_sessions(db: AsyncSession) -> None:
    await db.execute(delete(UserSession).where(UserSession.expires_at < datetime.now(UTC)))


async def revoke_user_sessions(db: AsyncSession, user_id: int) -> None:
    """禁用账号 / 改密后立即失效。"""
    await db.execute(delete(UserSession).where(UserSession.user_id == user_id))


def raise_unauthorized() -> None:
    raise Unauthorized()
