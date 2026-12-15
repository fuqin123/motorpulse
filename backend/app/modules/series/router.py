"""序列查询接口（单机趋势 / 小时汇总 / 历史）。"""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import current_user
from app.core.errors import BadRequest
from app.modules.asset.service import get_motor_by_code
from app.modules.auth.models import User
from app.modules.series.models import MotorSample, SampleHourly

router = APIRouter(prefix="/motors", tags=["series"])


def _range_start(range_: str, date_str: str | None, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """range: 24h / 7d / 30d；date: 查看历史某天（按展示时区）。"""
    now = datetime.now(UTC)
    if date_str:
        day = datetime.strptime(date_str, "%Y-%m-%d").date()
        start = datetime(day.year, day.month, day.day, tzinfo=tz).astimezone(UTC)
        return start, start + timedelta(days=1)
    if range_ == "24h":
        return now - timedelta(hours=24), now
    if range_ == "7d":
        return now - timedelta(days=7), now
    if range_ == "30d":
        return now - timedelta(days=30), now
    raise BadRequest("range 只支持 24h/7d/30d")


@router.get("/{code}/series")
async def motor_series(
    code: str,
    metric: str = Query("temp", pattern="^(temp|current|vib|load)$"),
    range_: str = Query("24h", alias="range", pattern="^(24h|7d|30d)$"),
    date: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    _: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """原始样本序列。date 参数用于历史回看。"""
    tz = ZoneInfo(get_settings().tz)
    motor = await get_motor_by_code(db, code)
    start, end = _range_start(range_, date, tz)
    if (end - start) > timedelta(hours=36):
        # 超过 24h 用小时汇总，避免大扫描
        rows = (await db.execute(
            select(SampleHourly).where(
                SampleHourly.motor_id == motor.id, SampleHourly.hour_at >= start, SampleHourly.hour_at < end
            ).order_by(SampleHourly.hour_at)
        )).scalars().all()
        items = []
        for h in rows:
            ts = h.hour_at.astimezone(tz).strftime("%m-%d %H:%M")
            if metric == "temp":
                items.append({"t": ts, "v": h.temp_avg, "min": h.temp_min, "max": h.temp_max})
            elif metric in ("current", "load"):
                v = h.amp_avg if metric == "current" else h.load_avg
                items.append({"t": ts, "v": v, "min": h.amp_min, "max": h.amp_max} if metric == "current" else {"t": ts, "v": v})
            else:
                items.append({"t": ts, "v": h.vib_avg, "min": h.vib_min, "max": h.vib_max})
        return {"motor": motor.code, "metric": metric, "range": range_, "granularity": "hourly", "items": items}

    rows = (await db.execute(
        select(MotorSample).where(
            MotorSample.motor_id == motor.id, MotorSample.slot_at >= start, MotorSample.slot_at < end
        ).order_by(MotorSample.slot_at)
    )).scalars().all()
    items = []
    for s in rows:
        ts = s.slot_at.astimezone(tz).strftime("%m-%d %H:%M")
        if metric == "temp":
            items.append({"t": ts, "v": s.temp, "backfilled": s.backfilled})
        elif metric == "current":
            vals = [v for v in (s.current_a, s.current_b, s.current_c) if v is not None]
            items.append({"t": ts, "v": round(sum(vals) / len(vals), 1) if vals else None,
                          "a": s.current_a, "b": s.current_b, "c": s.current_c, "backfilled": s.backfilled})
        elif metric == "load":
            vals = [v for v in (s.current_a, s.current_b, s.current_c) if v is not None]
            avg = sum(vals) / len(vals) if vals else None
            items.append({"t": ts, "v": round(avg / motor.rated_current_a * 100, 1) if avg else None, "backfilled": s.backfilled})
        else:
            items.append({"t": ts, "v": s.vib_total, "x": s.vib_x, "y": s.vib_y, "z": s.vib_z, "backfilled": s.backfilled})
    return {"motor": motor.code, "metric": metric, "range": range_, "granularity": "raw", "items": items}


@router.get("/{code}/hourly")
async def motor_hourly(
    code: str,
    hours: int = Query(24, ge=1, le=720),
    _: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    """小时聚合（热力图 / 长趋势）。"""
    tz = ZoneInfo(get_settings().tz)
    motor = await get_motor_by_code(db, code)
    start = datetime.now(UTC) - timedelta(hours=hours)
    rows = (await db.execute(
        select(SampleHourly).where(SampleHourly.motor_id == motor.id, SampleHourly.hour_at >= start).order_by(SampleHourly.hour_at)
    )).scalars().all()
    return {
        "motor": motor.code,
        "items": [
            {
                "hourAt": h.hour_at.astimezone(tz).isoformat(),
                "tempAvg": h.temp_avg, "ampAvg": h.amp_avg, "vibAvg": h.vib_avg, "loadAvg": h.load_avg,
                "sampleCount": h.sample_count, "okCount": h.ok_count,
            }
            for h in rows
        ],
    }
