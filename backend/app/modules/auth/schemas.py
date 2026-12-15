"""认证与用户接口 Schema。"""
from datetime import datetime

from app.shared.schema import CamelModel


class LoginIn(CamelModel):
    username: str
    password: str


class PasswordIn(CamelModel):
    old_password: str = ""
    new_password: str


class UserOut(CamelModel):
    id: int
    username: str
    display_name: str
    department: str
    job_title: str
    phone: str
    role: str
    data_scope: str
    feishu_open_id: str
    feishu_user_id: str
    status: str
    must_change_password: bool
    last_login_at: datetime | None = None


class UserCreateIn(CamelModel):
    username: str
    display_name: str
    password: str
    role: str = "viewer"
    data_scope: str = "all"
    department: str = ""
    job_title: str = ""
    phone: str = ""


class UserUpdateIn(CamelModel):
    display_name: str | None = None
    role: str | None = None
    data_scope: str | None = None
    department: str | None = None
    job_title: str | None = None
    phone: str | None = None


class StatusIn(CamelModel):
    status: str  # active / disabled


class BindFeishuIn(CamelModel):
    feishu_open_id: str = ""
    feishu_user_id: str = ""


class LoginOut(CamelModel):
    user: UserOut
    must_change_password: bool
