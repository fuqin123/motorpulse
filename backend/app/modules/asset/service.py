"""台账业务逻辑与 Excel 导入导出。"""
import io
import math
from datetime import date

from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequest, NotFound
from app.modules.asset.models import Gateway, Line, Motor, Sensor, Zone
from app.modules.auth.models import User

MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2MB


async def get_motor_by_code(db: AsyncSession, code: str) -> Motor:
    row = await db.execute(select(Motor).where(Motor.code == code))
    motor = row.scalar_one_or_none()
    if not motor:
        raise NotFound(f"电机 {code} 不存在")
    return motor


async def zone_line_maps(db: AsyncSession) -> tuple[dict[int, Zone], dict[int, Line]]:
    zones = {z.id: z for z in (await db.execute(select(Zone))).scalars()}
    lines = {l.id: l for l in (await db.execute(select(Line))).scalars()}
    return zones, lines


# ---------------- Excel ----------------

MOTOR_TEMPLATE_HEADERS = [
    "电机编码", "名称", "区域编码", "产线编码", "负责人工号", "功率分类(H/M/L)",
    "额定功率kW", "额定电压V", "额定电流A", "运行电流下限A", "变频器型号", "投运日期", "位置",
]
GATEWAY_HEADERS = ["网关编码", "名称", "地址", "端口", "帧格式(rtu/tcp)", "品牌", "型号", "固件"]
SENSOR_HEADERS = [
    "传感器编码", "电机编码", "网关编码", "类型(temperature/current/vibration)", "名称",
    "从站地址", "寄存器地址", "寄存器数量", "倍率", "单位",
]


def build_template_xlsx() -> bytes:
    """三张导入模板：电机台账 / 网关 / 传感器点位。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "电机台账"
    ws.append(MOTOR_TEMPLATE_HEADERS)
    ws.append(["M-101", "示例电机", "P1", "L11", "zhang", "M", 315, 690, 300, 30, "ABB ACS880", "2021-05-01", "一期生料车间"])
    ws2 = wb.create_sheet("网关")
    ws2.append(GATEWAY_HEADERS)
    ws2.append(["GW-06", "示例网关", "192.168.10.20", 10123, "rtu", "LoRa", "GW100", "v2.4.1"])
    ws3 = wb.create_sheet("传感器点位")
    ws3.append(SENSOR_HEADERS)
    ws3.append(["T-M-101-01", "M-101", "GW-01", "temperature", "绕组温度", 5, 0, 1, 0.1, "℃"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell(row, idx: int):
    v = row[idx] if idx < len(row) else None
    if isinstance(v, str):
        v = v.strip()
        if v == "":
            return None
    return v


def _parse_date(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


async def parse_motors_xlsx(db: AsyncSession, content: bytes) -> dict:
    """解析 → 校验 → 返回预览（新增/更新/错误行），不落库。"""
    if len(content) > MAX_UPLOAD_BYTES:
        raise BadRequest("文件超过 2MB 限制")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as e:
        raise BadRequest(f"无法解析 xlsx：{e}")
    ws = wb["电机台账"] if "电机台账" in wb.sheetnames else wb.active
    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        raise BadRequest("没有数据行")
    zones, lines = await zone_line_maps(db)
    zone_by_code = {z.code: z for z in zones.values()}
    line_by_code = {l.code: l for l in lines.values()}
    owners = {u.username: u for u in (await db.execute(select(User))).scalars()}
    existing = {m.code: m for m in (await db.execute(select(Motor))).scalars()}

    errors: list[str] = []
    valid: list[dict] = []
    for i, row in enumerate(rows[1:], start=2):
        if all(v is None for v in row):
            continue
        code = _cell(row, 0)
        if not code:
            errors.append(f"第{i}行：电机编码为空")
            continue
        zone = zone_by_code.get(str(_cell(row, 2) or ""))
        line = line_by_code.get(str(_cell(row, 3) or ""))
        power = str(_cell(row, 5) or "M").upper()
        rated_kw = _cell(row, 6)
        rated_volt = _cell(row, 7)
        rated_amps = _cell(row, 8)
        if not zone:
            errors.append(f"第{i}行：区域编码不存在（{row[2]}）")
            continue
        if not line or line.zone_id != zone.id:
            errors.append(f"第{i}行：产线编码不存在或不属于该区域（{row[3]}）")
            continue
        if power not in ("H", "M", "L"):
            errors.append(f"第{i}行：功率分类必须是 H/M/L")
            continue
        try:
            rated_kw_f = float(rated_kw)
            volt_f = float(rated_volt)
            amp_f = float(rated_amps)
            if rated_kw_f <= 0 or volt_f <= 0 or amp_f <= 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append(f"第{i}行：额定功率/电压/电流必须为正数")
            continue
        owner = owners.get(str(_cell(row, 4) or "").lower())
        valid.append(
            dict(
                code=str(code), name=str(_cell(row, 1) or code), zone_id=zone.id, line_id=line.id,
                owner_user_id=owner.id if owner else None, power_class=power,
                rated_kw=rated_kw_f, rated_volt=volt_f, rated_current_a=amp_f,
                running_current_min_a=float(_cell(row, 9) or 0),
                vfd_model=str(_cell(row, 10) or ""), install_date=_parse_date(_cell(row, 11)),
                location=str(_cell(row, 12) or ""),
            )
        )
    to_create = [v for v in valid if v["code"] not in existing]
    to_update = [v for v in valid if v["code"] in existing]
    return dict(total_rows=len(valid), to_create=to_create, to_update=to_update, errors=errors,
                sample=[{"code": v["code"], "name": v["name"]} for v in valid[:10]])


async def apply_motors_import(db: AsyncSession, parsed: dict) -> tuple[int, int]:
    created = updated = 0
    existing = {m.code: m for m in (await db.execute(select(Motor))).scalars()}
    for v in parsed["to_create"]:
        db.add(Motor(**v))
        created += 1
    for v in parsed["to_update"]:
        m = existing[v["code"]]
        for k, val in v.items():
            setattr(m, k, val)
        updated += 1
    await db.flush()
    return created, updated


async def parse_sensors_xlsx(db: AsyncSession, content: bytes) -> dict:
    if len(content) > MAX_UPLOAD_BYTES:
        raise BadRequest("文件超过 2MB 限制")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as e:
        raise BadRequest(f"无法解析 xlsx：{e}")
    ws = wb["传感器点位"] if "传感器点位" in wb.sheetnames else wb.active
    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        raise BadRequest("没有数据行")
    motors = {m.code: m for m in (await db.execute(select(Motor))).scalars()}
    gateways = {g.code: g for g in (await db.execute(select(Gateway))).scalars()}
    existing = {s.code: s for s in (await db.execute(select(Sensor))).scalars()}
    kinds = ("temperature", "current", "vibration")

    errors: list[str] = []
    valid: list[dict] = []
    for i, row in enumerate(rows[1:], start=2):
        if all(v is None for v in row):
            continue
        code = _cell(row, 0)
        motor = motors.get(str(_cell(row, 1) or ""))
        gw = gateways.get(str(_cell(row, 2) or ""))
        kind = str(_cell(row, 3) or "")
        try:
            slave = int(_cell(row, 5))
            addr = int(_cell(row, 6))
            count = int(_cell(row, 7) or 1)
            scale = float(_cell(row, 8) or 1.0)
        except (TypeError, ValueError):
            errors.append(f"第{i}行：从站/寄存器/倍率数值不合法")
            continue
        if not code:
            errors.append(f"第{i}行：传感器编码为空")
            continue
        if not motor:
            errors.append(f"第{i}行：电机编码不存在（{row[1]}）")
            continue
        if not gw:
            errors.append(f"第{i}行：网关编码不存在（{row[2]}）")
            continue
        if kind not in kinds:
            errors.append(f"第{i}行：类型必须是 temperature/current/vibration")
            continue
        if not (1 <= slave <= 247):
            errors.append(f"第{i}行：从站地址必须在 1-247")
            continue
        if not (0 <= addr <= 65535) or not (1 <= count <= 16):
            errors.append(f"第{i}行：寄存器地址/数量越界")
            continue
        valid.append(dict(
            code=str(code), motor_id=motor.id, gateway_id=gw.id, kind=kind,
            name=str(_cell(row, 4) or ""), slave_id=slave, register_address=addr,
            register_count=count, scale=scale, unit=str(_cell(row, 9) or ""),
        ))
    to_create = [v for v in valid if v["code"] not in existing]
    to_update = [v for v in valid if v["code"] in existing]
    return dict(total_rows=len(valid), to_create=to_create, to_update=to_update, errors=errors,
                sample=[{"code": v["code"], "kind": v["kind"]} for v in valid[:10]])


async def apply_sensors_import(db: AsyncSession, parsed: dict) -> tuple[int, int]:
    created = updated = 0
    existing = {s.code: s for s in (await db.execute(select(Sensor))).scalars()}
    for v in parsed["to_create"]:
        db.add(Sensor(**v))
        created += 1
    for v in parsed["to_update"]:
        s = existing[v["code"]]
        for k, val in v.items():
            setattr(s, k, val)
        updated += 1
    await db.flush()
    return created, updated


async def parse_gateways_xlsx(db: AsyncSession, content: bytes) -> dict:
    if len(content) > MAX_UPLOAD_BYTES:
        raise BadRequest("文件超过 2MB 限制")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as e:
        raise BadRequest(f"无法解析 xlsx：{e}")
    ws = wb["网关"] if "网关" in wb.sheetnames else wb.active
    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        raise BadRequest("没有数据行")
    existing = {g.code: g for g in (await db.execute(select(Gateway))).scalars()}
    errors: list[str] = []
    valid: list[dict] = []
    for i, row in enumerate(rows[1:], start=2):
        if all(v is None for v in row):
            continue
        code = _cell(row, 0)
        if not code:
            errors.append(f"第{i}行：网关编码为空")
            continue
        try:
            port = int(_cell(row, 3) or 10123)
        except (TypeError, ValueError):
            errors.append(f"第{i}行：端口不合法")
            continue
        framer = str(_cell(row, 4) or "rtu").lower()
        if framer not in ("rtu", "tcp"):
            errors.append(f"第{i}行：帧格式必须是 rtu/tcp")
            continue
        valid.append(dict(
            code=str(code), name=str(_cell(row, 1) or code), host=str(_cell(row, 2) or ""),
            port=port, framer=framer, brand=str(_cell(row, 5) or ""),
            model=str(_cell(row, 6) or ""), firmware=str(_cell(row, 7) or ""),
        ))
    to_create = [v for v in valid if v["code"] not in existing]
    to_update = [v for v in valid if v["code"] in existing]
    return dict(total_rows=len(valid), to_create=to_create, to_update=to_update, errors=errors, sample=[])


async def apply_gateways_import(db: AsyncSession, parsed: dict) -> tuple[int, int]:
    created = updated = 0
    existing = {g.code: g for g in (await db.execute(select(Gateway))).scalars()}
    for v in parsed["to_create"]:
        db.add(Gateway(**v))
        created += 1
    for v in parsed["to_update"]:
        g = existing[v["code"]]
        for k, val in v.items():
            setattr(g, k, val)
        updated += 1
    await db.flush()
    return created, updated


async def export_motors_xlsx(db: AsyncSession) -> bytes:
    """电机台账导出（含最新快照指标列）。"""
    from app.modules.series.models import MotorLatest

    rows = await db.execute(
        select(Motor, MotorLatest).outerjoin(MotorLatest, MotorLatest.motor_id == Motor.id).order_by(Motor.code)
    )
    wb = Workbook()
    ws = wb.active
    ws.title = "电机台账"
    ws.append(MOTOR_TEMPLATE_HEADERS + ["温度℃", "平均电流A", "负载率%", "振动mm/s", "运行状态", "电机状态"])
    for m, latest in rows:
        zone = await db.get(Zone, m.zone_id)
        line = await db.get(Line, m.line_id)
        owner = await db.get(User, m.owner_user_id) if m.owner_user_id else None
        ws.append([
            m.code, m.name, zone.code if zone else "", line.code if line else "",
            owner.username if owner else "", m.power_class, m.rated_kw, m.rated_volt, m.rated_current_a,
            m.running_current_min_a, m.vfd_model, str(m.install_date or ""), m.location,
            float(latest.temp) if latest and latest.temp is not None else None,
            float(latest.avg_current) if latest and latest.avg_current is not None else None,
            round(float(latest.load_pct), 1) if latest and latest.load_pct is not None else None,
            float(latest.vib_total) if latest and latest.vib_total is not None else None,
            latest.operating_state if latest else "",
            latest.status if latest else "",
        ])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_rows_xlsx(headers: list[str], rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def is_nan(v) -> bool:
    return isinstance(v, float) and math.isnan(v)
