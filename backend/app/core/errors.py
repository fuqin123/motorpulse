"""错误码与统一错误响应 {code, message, details}。"""
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, details: Any = None, status_code: int | None = None):
        self.code = code
        self.message = message
        self.details = details
        if status_code:
            self.status_code = status_code
        super().__init__(message)


class Unauthorized(AppError):
    status_code = 401

    def __init__(self, message: str = "未登录或会话已过期"):
        super().__init__("UNAUTHORIZED", message, status_code=401)


class Forbidden(AppError):
    status_code = 403

    def __init__(self, message: str = "没有执行该操作的权限"):
        super().__init__("FORBIDDEN", message, status_code=403)


class Conflict(AppError):
    status_code = 409

    def __init__(self, message: str = "数据已被他人修改，请刷新后重试", details: Any = None):
        super().__init__("CONFLICT", message, details, status_code=409)


class NotFound(AppError):
    status_code = 404

    def __init__(self, message: str = "资源不存在"):
        super().__init__("NOT_FOUND", message, status_code=404)


class BadRequest(AppError):
    status_code = 400

    def __init__(self, message: str, details: Any = None):
        super().__init__("BAD_REQUEST", message, details, status_code=400)


def install_error_handlers(app) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "details": exc.details},
        )
