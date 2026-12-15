"""总览 / 分析 / 拓扑 / 系统状态接口。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import current_user
from app.modules.auth.models import User
from app.modules.report import service as report_service

router = APIRouter(tags=["report"])


@router.get("/overview")
async def overview(user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.overview(db, user)


@router.get("/overview/health")
async def overview_health(user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    data = await report_service.overview(db, user)
    return {"zoneHealth": data["zoneHealth"], "kpi": data["kpi"]}


@router.get("/overview/priority")
async def overview_priority(user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return {"items": (await report_service.overview(db, user))["priorityAlarms"]}


@router.get("/overview/trend")
async def overview_trend(hours: int = Query(24, ge=1, le=168), user: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.overview_trend(db, hours)


@router.get("/overview/rule-dist")
async def overview_rule_dist(days: int = Query(7, ge=1, le=90), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.rule_distribution(db, days)


@router.get("/overview/loop")
async def overview_loop(days: int = Query(7, ge=1, le=90), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.close_loop(db, days)


@router.get("/analysis/scatter")
async def analysis_scatter(mode: str = Query("threshold", pattern="^(threshold|absolute)$"), _: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.analysis_scatter(db, mode)


@router.get("/analysis/status")
async def analysis_status(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.analysis_status(db)


@router.get("/analysis/heat")
async def analysis_heat(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.analysis_heat(db)


@router.get("/analysis/power-compare")
async def analysis_power_compare(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.analysis_power_compare(db)


@router.get("/analysis/alarm-week")
async def analysis_alarm_week(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.analysis_alarm_week(db)


@router.get("/topology")
async def topology(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.topology(db)


@router.get("/system/status")
async def system_status(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    return await report_service.system_status(db)


@router.get("/policies/overview")
async def policies_overview(_: User = Depends(current_user), db: AsyncSession = Depends(get_session)):
    """策略页统计：模板 × 受影响电机数。"""
    from sqlalchemy import func, select

    from app.modules.alarm.models import PolicyTemplate
    from app.modules.asset.models import Motor

    templates = (await db.execute(select(PolicyTemplate).order_by(PolicyTemplate.is_default.desc(), PolicyTemplate.id))).scalars().all()
    counts = dict((await db.execute(
        select(Motor.policy_template_id, func.count()).where(Motor.enabled.is_(True)).group_by(Motor.policy_template_id)
    )).all())
    return [
        {
            "id": t.id, "name": t.name, "isDefault": t.is_default, "version": t.version,
            "tempLimit": t.temp_limit, "vibLimit": t.vib_limit, "imbalanceLimitPct": t.imbalance_limit_pct,
            "confirmCount": t.confirm_count, "motorCount": int(counts.get(t.id, 0)),
        }
        for t in templates
    ]
