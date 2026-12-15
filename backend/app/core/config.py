"""全局配置（pydantic-settings，环境变量优先）。"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 数据库
    database_url: str = "postgresql+asyncpg://motorpulse:motorpulse@localhost:15432/motorpulse"

    # 会话
    session_secret: str = "dev-secret-change-me"
    session_cookie: str = "mp_session"
    session_idle_hours: int = 12
    session_max_days: int = 7

    # 展示时区（库内一律 UTC）
    tz: str = "Asia/Shanghai"
    log_level: str = "INFO"

    # 飞书（留空 = mock 模式：只落库 + 日志，不真发）
    feishu_app_id: str = ""
    feishu_app_secret: str = ""
    public_base_url: str = "http://localhost:5173"

    # 采集（可被 settings 表覆盖，这里只是进程内缺省）
    period_min: int = 15          # 周期（分钟），1-120
    read_timeout_s: float = 3.0   # 单传感器读取超时
    cycle_budget_ratio: float = 0.6

    # 登录限速
    login_max_failures: int = 5
    login_lock_minutes: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
