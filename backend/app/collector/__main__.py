"""collector 进程入口：单实例 advisory lock、墙钟周期循环、APScheduler 辅助任务、优雅退出。"""
import asyncio
import os
import signal
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.collector import jobs
from app.collector.polling import align_slot, load_settings, run_cycle
from app.core.config import get_settings
from app.core.db import dispose_engine, get_maker, get_engine
from app.core.log import get_logger, setup_logging
from app.modules.collect.models import CollectorStatus, Cycle, Retry
from app.modules.notify.feishu import feishu_enabled, set_ws_connected

log = get_logger("collector")

_stop = asyncio.Event()
VERSION = "2.0.0"


async def acquire_singleton_lock() -> bool:
    """PostgreSQL 会话级 advisory lock，保证只有一个 collector。"""
    engine = get_engine()
    conn = await engine.connect()
    result = await conn.execute(text("select pg_try_advisory_lock(hashtext('motorpulse-collector'))"))
    got = result.scalar()
    if not got:
        await conn.close()
        return False
    # 连接保持打开即可持有锁；存到模块级避免 GC
    globals()["_lock_conn"] = conn
    return True


async def recover_on_startup(maker: async_sessionmaker) -> None:
    """启动恢复：遗留 running 周期标记 aborted，未完成传感器转补采。"""
    async with maker() as db:
        running = (await db.execute(select(Cycle).where(Cycle.status == "running"))).scalars().all()
        for c in running:
            c.status = "aborted"
            c.finished_at = datetime.now(UTC)
            log.warning("aborted leftover cycle", cycle=c.id, slot=str(c.slot_at))
        # 遗留 pending 补采保留（到期会被 retry_scan 处理/作废）
        await db.execute(update(CollectorStatus).values(
            id=1, pid=os.getpid(), version=VERSION, started_at=datetime.now(UTC),
            last_heartbeat_at=datetime.now(UTC), feishu_ws_connected=False, current_cycle_id=None,
        ))
        await db.commit()


async def cycle_loop(maker: async_sessionmaker) -> None:
    """墙钟对齐的周期循环。"""
    while not _stop.is_set():
        try:
            async with get_maker()() as db:
                cfg = await load_settings(db)
            period_s = max(1, int(cfg["period_min"])) * 60
            now = datetime.now(UTC)
            # 下一个槽位（含 2 秒缓冲）
            ts = int(now.timestamp())
            next_ts = ts - ts % period_s + period_s
            wait_s = next_ts - ts + 2
            log.info("next cycle", at=datetime.fromtimestamp(next_ts, tz=UTC).isoformat(), wait_s=wait_s)
            try:
                await asyncio.wait_for(_stop.wait(), timeout=max(0.0, wait_s))
                break  # 收到退出信号
            except asyncio.TimeoutError:
                pass
            slot = datetime.fromtimestamp(next_ts, tz=UTC)
            if _stop.is_set():
                break
            await run_cycle(maker, slot)
        except Exception as e:
            log.error("cycle loop error", error=str(e))
            await asyncio.sleep(5)


def start_feishu_ws_background() -> None:
    """真实凭据时启动飞书长连接（后台线程）；mock 模式直接标记。"""
    if not feishu_enabled():
        log.info("feishu mock mode (no app credentials); notifications are recorded only")
        return
    try:
        import lark_oapi as lark
        from lark_oapi.api.event.v1 import EventDispatcher

        cfg = get_settings()

        dispatcher = EventDispatcher.builder().register_p2_im_message_receive_v1(lambda *_: None).build()
        ws_client = lark.ws.Client(cfg.feishu_app_id, cfg.feishu_app_secret,
                                   event_dispatcher=dispatcher, log_level=lark.LogLevel.WARNING)

        import threading

        def _start():
            try:
                set_ws_connected(True)
                ws_client.start()
            except Exception as e:
                log.error("feishu ws crashed", error=str(e))
            finally:
                set_ws_connected(False)

        threading.Thread(target=_start, daemon=True, name="feishu-ws").start()
        log.info("feishu websocket starting")
    except Exception as e:
        log.error("feishu ws setup failed", error=str(e))


async def main() -> None:
    setup_logging(get_settings().log_level)
    maker = get_maker()

    if not await acquire_singleton_lock():
        log.error("another collector instance is running (advisory lock held); exiting")
        return

    await recover_on_startup(maker)
    start_feishu_ws_background()

    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(jobs.retry_scan, "interval", seconds=15, args=[maker], id="retry_scan", max_instances=1, coalesce=True)
    scheduler.add_job(jobs.command_scan, "interval", seconds=3, args=[maker], id="command_scan", max_instances=2, coalesce=True, misfire_grace_time=10)
    scheduler.add_job(jobs.watchdog, "interval", seconds=30, args=[maker], id="watchdog", max_instances=1)
    scheduler.add_job(jobs.notify_dispatch_job, "interval", seconds=30, args=[maker], id="notify_dispatch", max_instances=1)
    scheduler.add_job(jobs.escalation_job, "interval", seconds=60, args=[maker], id="escalation", max_instances=1)
    scheduler.add_job(jobs.rollup_job, "cron", minute=5, args=[maker], id="rollup")
    scheduler.add_job(jobs.baseline_job, "cron", hour=2, minute=0, args=[maker], id="baseline")
    scheduler.add_job(jobs.retention_job, "cron", hour=2, minute=30, args=[maker], id="retention")
    scheduler.add_job(jobs.partition_ensure_job, "cron", day_of_week="mon", hour=3, args=[maker], id="partition_ensure")
    scheduler.start()
    log.info("collector started", pid=os.getpid(), version=VERSION)

    loop = asyncio.get_running_loop()

    def _sig(*_):
        log.info("sigterm received, draining")
        _stop.set()

    for s in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(s, _sig)

    try:
        await cycle_loop(maker)
    finally:
        scheduler.shutdown(wait=False)
        log.info("collector stopped")
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
