"""电机画像构建：模拟器与 seed 共用。功率分类与规格按确定性伪随机分配。"""
import random

from app.simulator.layout import MotorProfile, VOLT, rated_amps_of

_rng = random.Random(20261209)

# 功率分类：24 大 / 46 中 / 30 小（对齐原型）
POWER_QUEUE: list[str] = (
    ["H"] * 24 + ["M"] * 46 + ["L"] * 30
)
_rng.shuffle(POWER_QUEUE)

_kw_by_code: dict[str, tuple[str, float, float]] = {}


def power_class(code: str) -> str:
    seq = int(code.split("-")[1])
    p = POWER_QUEUE[(seq - 1) % len(POWER_QUEUE)]
    return p


def motor_spec(code: str) -> tuple[str, float, float, float]:
    """返回 (功率分类, 额定kW, 额定电压, 额定电流)。"""
    if code in _kw_by_code:
        return _kw_by_code[code]
    r = random.Random(f"mp-{code}")
    p = power_class(code)
    if p == "H":
        kw = round(r.uniform(900, 2600) / 10) * 10
    elif p == "M":
        kw = round(r.uniform(250, 750) / 10) * 10
    else:
        kw = round(r.uniform(45, 185) / 5) * 5
    volt = VOLT[p]
    amps = rated_amps_of(kw, volt)
    _kw_by_code[code] = (p, kw, volt, amps)
    return _kw_by_code[code]


def build_profile(code: str) -> MotorProfile:
    p, kw, volt, amps = motor_spec(code)
    return MotorProfile(code, p, kw, amps)
