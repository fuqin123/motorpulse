"""MotorPulse API 进程入口。"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.core.config import get_settings
from app.core.db import dispose_engine, get_engine, get_maker
from app.core.errors import install_error_handlers
from app.core.log import get_logger, setup_logging

log = get_logger("api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(get_settings().log_level)
    # 开发环境自动建表（生产走 alembic）；分区表 motor_samples 特殊处理
    await ensure_schema()
    yield
    await dispose_engine()


async def ensure_schema() -> None:
    """统一走 alembic（幂等：已到 head 不再执行）。分区预建见迁移与 collector 周任务。"""
    import asyncio
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = Config(str(ini))
    cfg.set_main_option("script_location", str(ini.parent / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    head = script.get_current_head()
    from app.core.db import get_engine

    def _current_rev(sync_conn):
        mc = MigrationContext.configure(sync_conn)
        return mc.get_current_revision()

    async with get_engine().connect() as conn:
        current = await conn.run_sync(_current_rev)
    if current != head:
        await asyncio.to_thread(command.upgrade, cfg, "head")
        log.info("alembic upgraded", head=head)


def create_app() -> FastAPI:
    app = FastAPI(title="MotorPulse API", version="2.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/v1/openapi.json")
    install_error_handlers(app)

    from app.modules.alarm.policy_router import router as policy_router
    from app.modules.alarm.router import router as alarm_router
    from app.modules.asset.router import router as asset_router
    from app.modules.audit.router import router as audit_router
    from app.modules.auth.router import router as auth_router, users_router
    from app.modules.collect.router import router as collect_router
    from app.modules.report.router import router as report_router
    from app.modules.series.router import router as series_router

    api = app
    api.include_router(auth_router, prefix="/api/v1")
    api.include_router(users_router, prefix="/api/v1")
    api.include_router(asset_router, prefix="/api/v1")
    api.include_router(collect_router, prefix="/api/v1")
    api.include_router(series_router, prefix="/api/v1")
    api.include_router(alarm_router, prefix="/api/v1")
    api.include_router(policy_router, prefix="/api/v1")
    api.include_router(report_router, prefix="/api/v1")
    api.include_router(audit_router, prefix="/api/v1")

    @api.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"ok": True}

    @api.get("/readyz", include_in_schema=False)
    async def readyz():
        async with get_engine().connect() as conn:
            await conn.execute(text("select 1"))
        return {"ok": True, "db": True}

    return app


app = create_app()
