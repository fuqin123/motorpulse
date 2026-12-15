"""演示数据种子：区域/产线/网关/100 电机/300 传感器/用户/模板/设置/历史数据/演示告警。

用法：
  uv run python -m scripts.seed          # 空库写入；已有数据时跳过（--force 重置）
  uv run python -m scripts.seed --force  # 清空重来
幂等、可反复执行；数据可随意丢失（用户要求），丢了重新跑一遍即可。
"""
import asyncio
import math
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text

# 让 `python -m scripts.seed` 能导入 app 包
sys.path.insert(0, ".")

from app.core.db import get_engine, get_maker  # noqa: E402
from app.core.log import setup_logging  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.modules.alarm.models import Alarm, AlarmRuleState, AlarmTimeline, PolicyTemplate  # noqa: E402
from app.modules.asset.models import Gateway, Line, Motor, Sensor, Zone  # noqa: E402
from app.modules.auth.models import User, UserFollow  # noqa: E402
from app.modules.collect.models import (  # noqa: E402
    CollectorStatus,
    Cycle,
    GatewayCycleStat,
    Setting,
    SensorStatus,
)
from app.modules.notify.models import Notification as Notif  # noqa: E402
from app.modules.series.models import MotorBaseline, MotorLatest, MotorSample, SampleHourly  # noqa: E402
from app.simulator import layout as L  # noqa: E402
from app.simulator.profiles import build_profile, motor_spec  # noqa: E402

log = setup_logging and None  # noqa: F841

ZONES = [
    {"code": "P1", "name": "一期生产线", "short": "一期产线", "color": "#0B7285", "count": 38, "owner": "zhang", "lines": [
        ("L11", "生料制备", ["生料磨主电机", "循环风机", "选粉机", "喂料皮带", "磨尾提升机"]),
        ("L12", "窑烧成", ["窑尾排风机", "高温风机", "篦冷机风机", "窑主传动", "入窑提升机"]),
        ("L13", "水泥粉磨", ["水泥磨主电机", "辊压机", "磨尾排风机", "出磨提升机"]),
        ("L14", "熟料输送", ["熟料链斗机", "熟料库顶风机", "卸料除尘风机"]),
    ]},
    {"code": "P3", "name": "三期生产线", "short": "三期产线", "color": "#1D4ED8", "count": 34, "owner": "li", "lines": [
        ("L31", "生料制备", ["生料磨主电机", "循环风机", "选粉机", "配料皮带"]),
        ("L32", "烧成系统", ["窑尾排风机", "高温风机", "篦冷机风机", "窑主传动"]),
        ("L33", "水泥粉磨", ["水泥磨主电机", "辊压机", "磨尾排风机", "出磨提升机"]),
        ("L34", "包装发运", ["包装机", "装车机", "入库提升机"]),
    ]},
    {"code": "A1", "name": "一期辅机房", "short": "一期辅机", "color": "#6D28D9", "count": 16, "owner": "wang", "lines": [
        ("AU11", "空压站", ["离心空压机", "螺杆空压机", "冷干机", "储气罐风机"]),
        ("AU12", "循环水", ["循环水泵", "冷却塔风机", "加药泵"]),
        ("AU13", "通风空调", ["机房空调机组", "排烟风机", "轴流风机"]),
    ]},
    {"code": "A3", "name": "三期辅机房", "short": "三期辅机", "color": "#B45309", "count": 12, "owner": "chen", "lines": [
        ("AU31", "空压站", ["螺杆空压机", "冷干机", "储气罐风机"]),
        ("AU32", "循环水", ["循环水泵", "冷却塔风机", "加药泵"]),
    ]},
]

USERS = [
    {"username": "admin", "display_name": "系统管理员", "role": "admin", "data_scope": "all", "dept": "信息科", "title": "管理员", "pwd": "Admin@123"},
    {"username": "zhang", "display_name": "张伟", "role": "engineer", "data_scope": "all", "dept": "设备科", "title": "高级工程师", "pwd": "Zhang@123"},
    {"username": "li", "display_name": "李强", "role": "engineer", "data_scope": "all", "dept": "设备科", "title": "工程师", "pwd": "Li@12345"},
    {"username": "wang", "display_name": "王芳", "role": "engineer", "data_scope": "all", "dept": "设备科", "title": "工程师", "pwd": "Wang@1234"},
    {"username": "chen", "display_name": "陈明", "role": "engineer", "data_scope": "all", "dept": "设备科", "title": "助理工程师", "pwd": "Chen@1234"},
    {"username": "guest", "display_name": "访客", "role": "viewer", "data_scope": "all", "dept": "设备科", "title": "只读", "pwd": "Guest@123"},
]

POLICIES = [
    {"name": "通用 · 低压电机", "is_default": True, "temp_limit": 85, "vib_limit": 4.5, "imbalance_limit_pct": 10, "confirm_count": 3,
     "overload_deviation_pct": 10, "temp_warn_margin": 6, "temp_rise_limit": 1.0, "vib_warn_ratio": 0.9,
     "temp_deviation_pct": 8, "current_deviation_pct": 10, "vibration_deviation_pct": 30, "baseline_days": 30},
    {"name": "高压主传 · 磨机", "is_default": False, "temp_limit": 78, "vib_limit": 4.0, "imbalance_limit_pct": 8, "confirm_count": 5,
     "overload_deviation_pct": 8, "temp_warn_margin": 5, "temp_rise_limit": 0.8, "vib_warn_ratio": 0.9,
     "temp_deviation_pct": 6, "current_deviation_pct": 10, "vibration_deviation_pct": 25, "baseline_days": 30},
    {"name": "窑尾 · 高温风机", "is_default": False, "temp_limit": 92, "vib_limit": 5.5, "imbalance_limit_pct": 10, "confirm_count": 3,
     "overload_deviation_pct": 12, "temp_warn_margin": 6, "temp_rise_limit": 1.2, "vib_warn_ratio": 0.9,
     "temp_deviation_pct": 8, "current_deviation_pct": 12, "vibration_deviation_pct": 30, "baseline_days": 30},
    {"name": "水泥磨 · 辊压机", "is_default": False, "temp_limit": 80, "vib_limit": 4.8, "imbalance_limit_pct": 9, "confirm_count": 4,
     "overload_deviation_pct": 10, "temp_warn_margin": 6, "temp_rise_limit": 1.0, "vib_warn_ratio": 0.9,
     "temp_deviation_pct": 8, "current_deviation_pct": 10, "vibration_deviation_pct": 30, "baseline_days": 30},
    {"name": "辅机房 · 风机水泵", "is_default": False, "temp_limit": 75, "vib_limit": 3.8, "imbalance_limit_pct": 10, "confirm_count": 3,
     "overload_deviation_pct": 10, "temp_warn_margin": 5, "temp_rise_limit": 0.8, "vib_warn_ratio": 0.9,
     "temp_deviation_pct": 8, "current_deviation_pct": 10, "vibration_deviation_pct": 25, "baseline_days": 30},
]

COLLECT_SETTINGS = {
    "period_min": 15, "read_timeout_s": 3.0, "cycle_budget_ratio": 0.6,
    "retry_backoff_min": [1, 3, 9], "retry_max_attempts": 3,
    "breaker_threshold": 5, "breaker_cooldown_s": 60,
}
NOTIFY_SETTINGS = {
    "switches": {"crit": True, "warn": True, "info": False},
    "silent": {"enabled": True, "start": "17:30", "end": "08:30"},
    "groupChatId": "mock-group-chat",
    "groupChatName": "设备运维告警群",
    "levels": [
        {"level": 1, "target": "owner", "minutesCrit": 5, "minutesWarn": 30},
        {"level": 2, "target": "user:li", "minutesCrit": 30, "minutesWarn": 120},
        {"level": 3, "target": "user:admin", "minutesCrit": 120, "minutesWarn": 240},
    ],
}


def assign_motor_locations():
    """与原型一致：按区域台数在产线间均分，名称循环 + 序号后缀。返回 [(seq, zone, line, name)]。"""
    out = []
    seq = 1
    for z in ZONES:
        per_line = math.ceil(z["count"] / len(z["lines"]))
        for line_idx, (lcode, lname, items) in enumerate(z["lines"]):
            for k in range(per_line):
                if sum(1 for o in out if o[1]["code"] == z["code"]) >= z["count"]:
                    break
                base = items[k % len(items)]
                suffix = "" if k < len(items) else f" {k // len(items) + 1}#"
                out.append((seq, z, z["lines"][line_idx], base + suffix))
                seq += 1
    return out


async def wipe():
    async with get_engine().begin() as conn:
        await conn.execute(text(
            "truncate table alarm_timeline, alarm_rule_states, alarms, notifications, audit_logs, "
            "login_audit, sessions, user_follows, users, sensor_status, read_failures, retries, commands, "
            "gateway_cycle_stats, cycles, collector_status, settings, motor_latest, sample_hourly, "
            "motor_baselines, sensors, motors, gateways, lines, zones, policy_templates restart identity cascade"
        ))


async def seed(force: bool = False) -> None:
    async with get_maker()() as db:
        n = await db.scalar(select(func.count()).select_from(Motor))
        if n and not force:
            print(f"已有 {n} 台电机数据，跳过（--force 可重置）")
            return
        if n:
            print("清空现有数据…")
            await db.rollback()
            await wipe()

        # ---------- 用户 ----------
        users = {}
        for u in USERS:
            row = User(
                username=u["username"], display_name=u["display_name"], department=u["dept"],
                job_title=u["title"], role=u["role"], data_scope=u["data_scope"],
                password_hash=hash_password(u["pwd"]), status="active",
            )
            db.add(row)
            users[u["username"]] = row
        await db.flush()

        # ---------- 策略模板 ----------
        templates = {}
        for p in POLICIES:
            row = PolicyTemplate(**{k: v for k, v in p.items()})
            db.add(row)
            templates[p["name"]] = row
        await db.flush()

        # ---------- 区域 / 产线 ----------
        zones = {}
        lines = {}
        for z in ZONES:
            zr = Zone(code=z["code"], name=z["name"], color=z["color"])
            db.add(zr)
            zones[z["code"]] = (zr, z)
        await db.flush()
        for z in ZONES:
            for lcode, lname, _ in z["lines"]:
                lr = Line(zone_id=zones[z["code"]][0].id, code=lcode, name=lname)
                db.add(lr)
                lines[lcode] = lr
        await db.flush()

        # ---------- 网关 ----------
        gateways = {}
        for gw_no in range(1, L.GATEWAY_COUNT + 1):
            g = Gateway(
                code=f"GW-{gw_no:02d}", name=f"GW-{gw_no:02d} {'一期辅机网关' if gw_no == 1 else f'厂区网关{gw_no:02d}'}",
                host="127.0.0.1", port=L.gateway_port(gw_no), framer="rtu",
                brand="LoRa", model="GW100", firmware=f"v2.4.{gw_no}",
            )
            db.add(g)
            gateways[gw_no] = g
        await db.flush()

        # ---------- 电机 + 传感器 ----------
        locs = assign_motor_locations()
        motors = {}
        for seq, z, (lcode, lname, _), name in locs:
            code = f"M-{seq:03d}"
            power, kw, volt, amps = motor_spec(code)
            gw_no = L.gateway_no(seq)
            sl = L.slaves(seq)
            owner = z["owner"]
            if power == "H":
                tname = "高压主传 · 磨机" if z["code"] == "P1" else "窑尾 · 高温风机"
            elif z["code"] in ("A1", "A3"):
                tname = "辅机房 · 风机水泵"
            elif lcode in ("L13",):
                tname = "水泥磨 · 辊压机"
            else:
                tname = "通用 · 低压电机"
            m = Motor(
                code=code, name=name,
                zone_id=zones[z["code"]][0].id, line_id=lines[lcode].id,
                owner_user_id=users[owner].id,
                power_class=power, rated_kw=kw, rated_volt=volt, rated_current_a=amps,
                running_current_min_a=max(5.0, round(amps * 0.25, 1)),
                off_current_max_a=0.5,
                vfd_model="ABB ACS880 MV" if power == "H" else ("ABB ACS880" if power == "M" else "ABB ACS580"),
                install_date=datetime(2021, 1 + seq % 8, 1 + seq % 27).date(),
                last_maint_date=datetime(2026, 1 + seq % 9, 1 + seq % 27).date(),
                location=f"{z['name']} · {lname}",
                policy_template_id=templates[tname].id,
            )
            db.add(m)
            motors[code] = m
            await db.flush()

            tv_code, cur_code = f"T-{code}-01", f"C-{code}-02"
            db.add(Sensor(motor_id=m.id, gateway_id=gateways[gw_no].id, code=tv_code,
                          kind="temperature", name="外壳温度", slave_id=sl["tv"],
                          register_address=0, register_count=1, scale=0.1, unit="℃"))
            db.add(Sensor(motor_id=m.id, gateway_id=gateways[gw_no].id, code=f"V-{code}-01",
                          kind="vibration", name="三轴振动", slave_id=sl["tv"],
                          register_address=1, register_count=3, scale=0.1, unit="mm/s"))
            db.add(Sensor(motor_id=m.id, gateway_id=gateways[gw_no].id, code=cur_code,
                          kind="current", name="三相电流", slave_id=sl["cur"],
                          register_address=0, register_count=3, scale=1.0, unit="A"))
        await db.flush()
        print(f"电机 {len(motors)} 台、传感器 {len(motors) * 3} 个、网关 {len(gateways)} 台")

        # ---------- 设置 ----------
        db.add(Setting(key="collect", value=COLLECT_SETTINGS))
        db.add(Setting(key="notify", value=NOTIFY_SETTINGS))
        db.add(CollectorStatus(id=1, pid=0, version="2.0.0"))

        # ---------- 历史数据：快照 + 24h 样本 + 7 天小时汇总 + 基线 ----------
        import time as _time

        now = datetime.now(UTC)
        period = timedelta(minutes=15)
        slot_now = now.replace(second=0, microsecond=0)
        sensor_map = {}
        for s in (await db.execute(select(Sensor))).scalars():
            sensor_map[(s.motor_id, s.kind)] = s

        latest_rows = []
        sample_rows = []
        hourly_rows = []
        for code, m in motors.items():
            prof = build_profile(code)
            t = _time.time()
            temp = prof.temp(t)
            ia, ib, ic = prof.amps(t)
            vx, vy, vz = prof.vib(t)
            ia, ib, ic, vx, vy, vz = round(ia, 1), round(ib, 1), round(ic, 1), round(vx, 2), round(vy, 2), round(vz, 2)
            vt = round(math.sqrt(vx * vx + vy * vy + vz * vz), 2)
            avg_cur = round((ia + ib + ic) / 3, 1)
            stopped = prof.stopped
            standby = prof.standby
            op_state = "off" if stopped else ("standby" if standby else "running")
            load = round(avg_cur / m.rated_current_a * 100, 1)

            # 演示告警对应的电机状态
            demo_status = {"M-013": "crit", "M-047": "crit", "M-008": "warn", "M-026": "warn",
                           "M-063": "warn", "M-081": "warn"}.get(code, "ok")

            latest_rows.append({"motor_id": m.id, "slot_at": slot_now, "temp": temp, "current_a": ia,
                                "current_b": ib, "current_c": ic, "avg_current": avg_cur,
                                "load_pct": load, "imbalance_pct": prof.imbalance,
                                "vib_x": vx, "vib_y": vy, "vib_z": vz, "vib_total": vt,
                                "operating_state": op_state, "status": demo_status,
                                "quality": 1 if code in ("M-017", "M-058", "M-071") else 0,
                                "updated_at": now})

            # 24h × 15min 样本
            for k in range(96):
                tt = _time.time() - (96 - k) * 900
                st = slot_now - (96 - k) * period
                tp = round(prof.temp(tt), 1)
                a1, b1, c1 = prof.amps(tt)
                x1, y1, z1 = prof.vib(tt)
                s_vt = round(math.sqrt(x1 * x1 + y1 * y1 + z1 * z1), 2)
                partial = code in ("M-017",) and k % 3 == 0  # 通信故障电机的断点
                sample_rows.append({
                    "slot_at": st, "motor_id": m.id, "cycle_id": None,
                    "temp": None if partial else tp,
                    "current_a": round(a1, 1), "current_b": round(b1, 1), "current_c": round(c1, 1),
                    "vib_x": round(x1, 2), "vib_y": round(y1, 2), "vib_z": round(z1, 2),
                    "vib_total": s_vt, "quality": 1 if partial else 0, "backfilled": False,
                })

            # 7 天小时汇总
            base_t, base_c, base_v = prof.base_temp, prof.rated_amps * prof.base_load / 100, prof.base_vib
            for h in range(168):
                ht = slot_now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=167 + 1 - h)
                jitter = 1 + 0.05 * math.sin(h / 7 * math.pi)
                hourly_rows.append({
                    "motor_id": m.id, "hour_at": ht,
                    "temp_avg": round(base_t * jitter, 2), "temp_min": round(base_t * jitter - 2.5, 2), "temp_max": round(base_t * jitter + 2.5, 2),
                    "amp_avg": round(base_c * jitter, 2), "amp_min": round(base_c * jitter - 3, 2), "amp_max": round(base_c * jitter + 3, 2),
                    "vib_avg": round(base_v * jitter, 2), "vib_min": round(max(0.1, base_v * jitter - 0.3), 2), "vib_max": round(base_v * jitter + 0.3, 2),
                    "load_avg": round(prof.base_load * jitter, 1), "sample_count": 4, "ok_count": 4,
                })

        # 分批插入（样本 ~9600 行 / 汇总 ~16800 行）
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        for i in range(0, len(sample_rows), 2000):
            await db.execute(pg_insert(MotorSample).values(sample_rows[i:i + 2000]))
        for i in range(0, len(hourly_rows), 2000):
            await db.execute(pg_insert(SampleHourly).values(hourly_rows[i:i + 2000]))
        for i in range(0, len(latest_rows), 200):
            await db.execute(pg_insert(MotorLatest).values(latest_rows[i:i + 200]))
        print(f"样本 {len(sample_rows)} 行、小时汇总 {len(hourly_rows)} 行、快照 {len(latest_rows)} 行")

        # 基线（运行状态均值）
        baseline_rows = []
        for code, m in motors.items():
            prof = build_profile(code)
            if prof.stopped or prof.standby:
                continue
            baseline_rows += [
                {"motor_id": m.id, "operating_state": "running", "metric": "temp", "mean": round(prof.base_temp, 3), "sample_count": 300, "computed_at": now},
                {"motor_id": m.id, "operating_state": "running", "metric": "current", "mean": round(prof.rated_amps * prof.base_load / 100, 3), "sample_count": 300, "computed_at": now},
                {"motor_id": m.id, "operating_state": "running", "metric": "vib", "mean": round(prof.base_vib, 3), "sample_count": 300, "computed_at": now},
            ]
        for i in range(0, len(baseline_rows), 500):
            await db.execute(pg_insert(MotorBaseline).values(baseline_rows[i:i + 500]))

        # ---------- 历史 cycles ----------
        for k in range(4, 0, -1):
            st = slot_now - k * period
            dur = 55000 + (k * 9137) % 20000
            cyc = Cycle(slot_at=st, status="completed", started_at=st, finished_at=st + timedelta(seconds=dur / 1000),
                        duration_ms=dur, total_sensors=len(motors) * 3, ok_sensors=len(motors) * 3 - (2 if k == 1 else 0),
                        failed_sensors=2 if k == 1 else 0)
            db.add(cyc)
            await db.flush()
            for gw_no, g in gateways.items():
                db.add(GatewayCycleStat(cycle_id=cyc.id, gateway_id=g.id, duration_ms=dur // 5 + gw_no * 400,
                                        ok_sensors=60 - (1 if k == 1 and gw_no == 3 else 0),
                                        failed_sensors=1 if k == 1 and gw_no == 3 else 0))

        # ---------- 传感器状态（与故障注入一致） ----------
        faulted = {"T-M-058-01": ("down", 3, "timeout", "读取超时 3s"),
                   "C-M-071-03": ("degraded", 1, "exception", "非法地址异常码 2"),
                   "T-M-017-01": ("degraded", 1, "timeout", "读取超时 3s")}
        all_sensors = (await db.execute(select(Sensor))).scalars().all()
        for s in all_sensors:
            if s.code in faulted:
                status, fails, etype, emsg = faulted[s.code]
                db.add(SensorStatus(sensor_id=s.id, last_read_at=now - timedelta(minutes=15), last_ok_at=now - timedelta(hours=2),
                                    last_error_type=etype, last_error_msg=emsg, consecutive_failures=fails,
                                    ok_24h=88, fail_24h=8, status=status))
            else:
                db.add(SensorStatus(sensor_id=s.id, last_read_at=now - timedelta(minutes=12), last_ok_at=now - timedelta(minutes=12),
                                    ok_24h=96, fail_24h=0, status="ok"))

        # ---------- 演示告警 ----------
        await seed_demo_alarms(db, motors, users, templates, now, slot_now)

        # ---------- 关注关系 ----------
        for uname, codes in {"zhang": ["M-013", "M-008"], "li": ["M-047"], "wang": ["M-017"]}.items():
            for c in codes:
                db.add(UserFollow(user_id=users[uname].id, motor_id=motors[c].id))

        # ---------- 审计样本 ----------
        from app.modules.audit.models import AuditLog

        db.add(AuditLog(actor_user_id=users["admin"].id, actor_name="admin", action="policy.create",
                        entity_type="policy_template", entity_id="1", after={"name": "通用 · 低压电机"}, ip="10.1.6.31"))
        db.add(AuditLog(actor_user_id=users["admin"].id, actor_name="admin", action="motor.import",
                        entity_type="motor", affected_count=100, ip="10.1.6.31"))

        await db.commit()
        print("seed 完成")
        print("账号：admin/Admin@123（管理员）  zhang/Zhang@123（工程师）  guest/Guest@123（只读）")


async def seed_demo_alarms(db, motors, users, templates, now, slot_now):
    """6 条未闭环 + 4 条已闭环演示告警（与模拟器异常电机对应）。"""
    code_seq = 2400

    from app.modules.alarm.models import ADVICE

    async def mk(rule_type, category, level, status, motor_code, title, value, value_text, limit_text,
                 minutes_ago, breach=4, description=None, gateway_code=None, sensor_code=None):
        nonlocal code_seq
        code_seq += 1
        m = motors.get(motor_code)
        triggered = now - timedelta(minutes=minutes_ago)
        a = Alarm(
            code=f"A-{code_seq}", category=category, rule_type=rule_type,
            motor_id=m.id if m else None,
            level=level, status=status, title=title,
            description=description or f"{motor_code} {motors[motor_code].name}：{title}（连续 {breach} 个周期越限）",
            advice=ADVICE.get(rule_type, {}).get("advice", ""), value=value, value_text=value_text, limit_text=limit_text,
            breach_count=breach, first_breached_at=triggered, triggered_at=triggered,
        )
        db.add(a)
        await db.flush()
        db.add(AlarmTimeline(alarm_id=a.id, event="triggered", detail={"ruleType": rule_type}, created_at=triggered))
        db.add(AlarmTimeline(alarm_id=a.id, event="confirmed", detail={"count": breach}, created_at=triggered))
        db.add(AlarmRuleState(rule_type=rule_type, motor_id=m.id if m else None, consecutive_count=breach,
                              first_breached_at=triggered, active_alarm_id=a.id if status != "closed" else None,
                              last_value=value, updated_at=now))
        return a

    # 未闭环（与 latest 状态一致）
    await mk("temp_over", "condition", "crit", "pending", "M-013", "温度越限", 91.2, "91.2 ℃", "78 ℃", 135, 9)
    await mk("vib_over", "condition", "crit", "pending", "M-047", "振动超标", 6.1, "6.10 mm/s", "4.0 mm/s", 100, 7)
    await mk("imbalance", "condition", "warn", "pending", "M-008", "三相不平衡", 11.4, "11.4 %", "8 %", 302, 20)
    await mk("temp_warn", "condition", "warn", "acknowledged", "M-063", "温度接近上限", 83.4, "83.4 ℃", "> 72 ℃", 206, 14)
    await mk("temp_rise", "condition", "warn", "pending", "M-026", "温升速率偏高", 1.4, "1.40 ℃/天", "1.0 ℃/天", 490, 33)
    await mk("vib_rise", "condition", "warn", "pending", "M-081", "振动上升", 4.82, "4.82 mm/s", "> 3.60 mm/s", 665, 45)

    # 已闭环：链路类（自动闭环）
    for sensor_code, motor_code, minutes in (("C-M-058-01", "M-058", 1900), ("C-M-071-03", "M-071", 900), ("T-M-017-01", "M-017", 420)):
        m = motors[motor_code]
        a = Alarm(code=f"A-{code_seq + 1}", category="link", rule_type="sensor_comm",
                  motor_id=m.id, level="warn", status="closed", title="传感器通信异常",
                  description=f"{motor_code} 的 {sensor_code}：连续 3 个周期读取失败", advice=ADVICE["sensor_comm"]["advice"],
                  breach_count=3, first_breached_at=now - timedelta(minutes=minutes + 60),
                  triggered_at=now - timedelta(minutes=minutes + 55), recovery_at=now - timedelta(minutes=minutes),
                  closed_at=now - timedelta(minutes=minutes), close_reason="auto_recovered")
        code_seq += 1
        db.add(a)
        await db.flush()
        db.add(AlarmTimeline(alarm_id=a.id, event="triggered", created_at=a.triggered_at))
        db.add(AlarmTimeline(alarm_id=a.id, event="recovered", detail={"auto": True}, created_at=a.recovery_at))
        db.add(AlarmTimeline(alarm_id=a.id, event="closed", detail={"reason": "auto_recovered"}, created_at=a.closed_at))
    # 已闭环：人工闭环（严重）
    m = motors["M-033"]
    a = Alarm(code=f"A-{code_seq + 1}", category="condition", rule_type="vib_over",
              motor_id=m.id, level="crit", status="closed", title="振动超标",
              description=f"M-033 {m.name}：振动超标（连续 5 个周期越限）", advice="检查轴承、联轴器",
              value=4.6, value_text="4.60 mm/s", limit_text="4.0 mm/s", breach_count=5,
              first_breached_at=now - timedelta(hours=30), triggered_at=now - timedelta(hours=29),
              acked_at=now - timedelta(hours=28), acked_by=users["zhang"].id,
              assigned_to=users["zhang"].id, closed_at=now - timedelta(hours=26),
              closed_by=users["zhang"].id, close_reason="manual", resolution="更换电机前轴承，复测振动恢复正常")
    code_seq += 1
    db.add(a)
    await db.flush()
    db.add(AlarmTimeline(alarm_id=a.id, event="triggered", created_at=a.triggered_at))
    db.add(AlarmTimeline(alarm_id=a.id, event="acked", actor_user_id=users["zhang"].id, created_at=a.acked_at))
    db.add(AlarmTimeline(alarm_id=a.id, event="closed", actor_user_id=users["zhang"].id, detail={"resolution": "更换轴承"}, created_at=a.closed_at))

    # 送达记录（演示通知面板 p50/p95）
    alarms = (await db.execute(select(Alarm).where(Alarm.status != "closed"))).scalars().all()
    delays = [41, 47, 52, 63, 58, 71]
    for i, a in enumerate(alarms[:6]):
        triggered = a.triggered_at
        sent = triggered + timedelta(seconds=delays[i % len(delays)])
        db.add(Notif(alarm_id=a.id, kind="alarm", target_type="chat", target_id="mock-group-chat",
                     target_name="设备运维告警群", status="sent", feishu_message_id=f"mock-{a.id}",
                     triggered_at=triggered, sent_at=sent))


if __name__ == "__main__":
    setup_logging("WARNING")
    force = "--force" in sys.argv
    asyncio.run(seed(force=force))
