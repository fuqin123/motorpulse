"""认证 / 用户管理接口。"""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import COOKIE, current_user, require
from app.core.errors import BadRequest, Forbidden, NotFound
from app.core.log import get_logger
from app.core.security import (
    add_login_audit,
    check_login_throttle,
    create_session,
    destroy_session,
    hash_password,
    revoke_user_sessions,
    verify_password,
)
from app.modules.audit.service import write_audit
from app.modules.auth.models import User
from app.modules.auth.schemas import (
    BindFeishuIn,
    LoginIn,
    LoginOut,
    PasswordIn,
    StatusIn,
    UserCreateIn,
    UserOut,
    UserUpdateIn,
)

log = get_logger("auth")
router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])

VALID_ROLES = ("admin", "engineer", "viewer")


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return (fwd.split(",")[0].strip() if fwd else None) or (request.client.host if request.client else "")


@router.post("/login", response_model=LoginOut)
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_session)):
    username = body.username.strip().lower()
    ip = _client_ip(request)
    ua = request.headers.get("user-agent", "")
    await check_login_throttle(db, username, ip)

    row = await db.execute(select(User).where(User.username == username))
    user = row.scalar_one_or_none()
    ok = bool(user and user.status == "active" and verify_password(body.password, user.password_hash))
    if ok:
        assert user
        await add_login_audit(db, user.id, username, True, "ok", ip, ua)
        user.last_login_at = datetime.now(UTC)
        user.last_login_ip = ip
        token = await create_session(db, user, ip, ua)
        await db.commit()
        cfg = get_settings()
        secure = request.url.scheme == "https"
        response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=secure, max_age=cfg.session_max_days * 86400)
        log.info("login ok", username=username, ip=ip)
        return LoginOut(user=UserOut.model_validate(user), must_change_password=user.must_change_password)

    reason = "no_user" if not user else ("disabled" if user.status != "active" else "bad_password")
    await add_login_audit(db, user.id if user else None, username, False, reason, ip, ua)
    await db.commit()
    raise Unauthorized("工号或密码不正确")


@router.post("/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_session)):
    token = request.cookies.get(COOKIE)
    if token:
        await destroy_session(db, token)
    response.delete_cookie(COOKIE)
    await db.commit()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return UserOut.model_validate(user)


@router.put("/password")
async def change_password(body: PasswordIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    if len(body.new_password) < 8:
        raise BadRequest("新密码至少 8 位")
    if not verify_password(body.old_password, user.password_hash):
        raise BadRequest("原密码不正确")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    await write_audit(db, user, "user.password_change", "user", user.id, after={"username": user.username}, ip=_client_ip(request))
    await db.commit()
    return {"ok": True}


# ---------------- 用户管理（admin） ----------------


@users_router.get("", response_model=list[UserOut])
async def list_users(_: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    rows = await db.execute(select(User).order_by(User.username))
    return [UserOut.model_validate(u) for u in rows.scalars()]


@users_router.post("", response_model=UserOut, status_code=201)
async def create_user(body: UserCreateIn, request: Request, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    username = body.username.strip().lower()
    if not username:
        raise BadRequest("工号不能为空")
    if body.role not in VALID_ROLES:
        raise BadRequest("角色必须是 admin/engineer/viewer")
    if len(body.password) < 8:
        raise BadRequest("密码至少 8 位")
    exists = await db.scalar(select(func.count()).select_from(User).where(User.username == username))
    if exists:
        raise BadRequest("工号已存在", details={"username": username})
    user = User(
        username=username,
        display_name=body.display_name,
        password_hash=hash_password(body.password),
        role=body.role,
        data_scope=body.data_scope,
        department=body.department,
        job_title=body.job_title,
        phone=body.phone,
        must_change_password=True,
    )
    db.add(user)
    await db.flush()
    await write_audit(db, admin, "user.create", "user", user.id, after={"username": username, "role": body.role}, ip=_client_ip(request))
    await db.commit()
    return UserOut.model_validate(user)


@users_router.put("/{uid}", response_model=UserOut)
async def update_user(uid: int, body: UserUpdateIn, request: Request, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    user = await db.get(User, uid)
    if not user:
        raise NotFound("用户不存在")
    data = body.model_dump(exclude_none=True)
    if "role" in data and data["role"] not in VALID_ROLES:
        raise BadRequest("角色不合法")
    await write_audit(db, admin, "user.update", "user", uid, before={"role": user.role, "dataScope": user.data_scope}, after=data, ip=_client_ip(request))
    for k, v in data.items():
        setattr(user, k, v)
    await db.commit()
    return UserOut.model_validate(user)


@users_router.put("/{uid}/status")
async def set_status(uid: int, body: StatusIn, request: Request, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if body.status not in ("active", "disabled"):
        raise BadRequest("状态只允许 active/disabled")
    if uid == admin.id:
        raise BadRequest("不能禁用自己")
    user = await db.get(User, uid)
    if not user:
        raise NotFound("用户不存在")
    user.status = body.status
    if body.status == "disabled":
        await revoke_user_sessions(db, uid)  # 禁用后所有会话立即失效
    await write_audit(db, admin, "user.status", "user", uid, after={"status": body.status}, ip=_client_ip(request))
    await db.commit()
    return {"ok": True}


@users_router.put("/{uid}/password")
async def reset_password(uid: int, body: PasswordIn, request: Request, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    if len(body.new_password) < 8:
        raise BadRequest("密码至少 8 位")
    user = await db.get(User, uid)
    if not user:
        raise NotFound("用户不存在")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = True
    await revoke_user_sessions(db, uid)
    await write_audit(db, admin, "user.reset_password", "user", uid, ip=_client_ip(request))
    await db.commit()
    return {"ok": True}


@users_router.post("/{uid}/bind-feishu", response_model=UserOut)
async def bind_feishu(uid: int, body: BindFeishuIn, request: Request, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    user = await db.get(User, uid)
    if not user:
        raise NotFound("用户不存在")
    open_id = body.feishu_open_id.strip()
    if not open_id and body.feishu_user_id.strip():
        # 未手工填写时尝试通过手机号查询飞书 ID
        from app.modules.notify.feishu import lookup_user_by_phone

        info = await lookup_user_by_phone(user.phone)
        if info:
            open_id = info.get("open_id", "")
            user.feishu_user_id = info.get("user_id", "")
    user.feishu_open_id = open_id
    await write_audit(db, admin, "user.bind_feishu", "user", uid, after={"openId": open_id[:8] + "…"}, ip=_client_ip(request))
    await db.commit()
    return UserOut.model_validate(user)


@users_router.post("/{uid}/test-notify")
async def test_notify(uid: int, admin: User = Depends(require("admin")), db: AsyncSession = Depends(get_session)):
    from app.modules.notify.service import send_test

    user = await db.get(User, uid)
    if not user:
        raise NotFound("用户不存在")
    ok, detail = await send_test(db, user)
    await db.commit()
    return {"ok": ok, "detail": detail}
