"""规则判定（纯逻辑，表驱动，便于单测）。"""
from dataclasses import dataclass, field


@dataclass
class Policy:
    """解析后的电机策略（模板继承 + 单机覆盖）。"""

    temp_limit: float = 85
    temp_warn_margin: float = 6
    temp_rise_limit: float = 1.0
    current_base_factor: float = 1.0
    overload_deviation_pct: float = 10
    imbalance_limit_pct: float = 10
    vib_limit: float = 4.5
    vib_warn_ratio: float = 0.9
    confirm_count: int = 3
    temp_deviation_pct: float = 8
    current_deviation_pct: float = 10
    vibration_deviation_pct: float = 30
    baseline_days: int = 30
    offline_cycles: int = 2


@dataclass
class MotorSnapshot:
    """一次判定的输入。"""

    rated_current_a: float
    off_current_max_a: float
    running_current_min_a: float
    temp: float | None = None
    current_a: float | None = None
    current_b: float | None = None
    current_c: float | None = None
    vib_x: float | None = None
    vib_y: float | None = None
    vib_z: float | None = None
    vib_total: float | None = None
    operating_state: str = "off"  # off / standby / running
    # 近 24h 温度序列（温升速率用），旧→新
    temp_history_24h: list[float] = field(default_factory=list)
    # 基线（运行状态下的均值）
    baseline: dict[str, float] = field(default_factory=dict)  # temp/current/vib


@dataclass
class RuleOutcome:
    rule_type: str
    breaching: bool
    value: float | None
    level: str
    title: str
    limit_text: str
    value_text: str


def avg_current(s: MotorSnapshot) -> float | None:
    vals = [v for v in (s.current_a, s.current_b, s.current_c) if v is not None]
    return sum(vals) / len(vals) if vals else None


def temp_rise_slope(history: list[float]) -> float | None:
    """近 24h 温度线性回归斜率（℃/天）。"""
    n = len(history)
    if n < 8:
        return None
    xs = list(range(n))
    mx = sum(xs) / n
    my = sum(history) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return None
    slope_per_sample = sum((x - mx) * (y - my) for x, y in zip(xs, history)) / denom
    # 样本间隔 15 分钟 → 每天 96 个样本
    return round(slope_per_sample * 96, 2)


def evaluate_condition_rules(s: MotorSnapshot, p: Policy) -> list[RuleOutcome]:
    """电机状态类规则。停机/待机时跳过温度电流振动类；基线偏离只在运行时判定。"""
    out: list[RuleOutcome] = []
    avg = avg_current(s)
    if s.operating_state == "off":
        return out

    # 1. 温度越限 / 接近上限
    if s.temp is not None:
        out.append(RuleOutcome(
            "temp_over", s.temp > p.temp_limit, s.temp, "crit", "温度越限",
            f"{p.temp_limit:g} ℃", f"{s.temp:.1f} ℃",
        ))
        out.append(RuleOutcome(
            "temp_warn", s.temp > (p.temp_limit - p.temp_warn_margin), s.temp, "warn", "温度接近上限",
            f"> {p.temp_limit - p.temp_warn_margin:g} ℃", f"{s.temp:.1f} ℃",
        ))

    # 2. 过载
    if avg is not None and s.rated_current_a > 0:
        overload_limit = s.rated_current_a * p.current_base_factor * (1 + p.overload_deviation_pct / 100)
        out.append(RuleOutcome(
            "overload", avg > overload_limit, round(avg, 1), "crit", "过载",
            f"> 额定×{p.current_base_factor:g}(1+{p.overload_deviation_pct:g}%)={overload_limit:.0f} A", f"{avg:.1f} A",
        ))

    # 3. 三相不平衡
    vals = [v for v in (s.current_a, s.current_b, s.current_c) if v is not None]
    imb = None
    if len(vals) == 3 and avg:
        imb = max(abs(v - avg) for v in vals) / avg * 100
        crit = p.imbalance_limit_pct * 1.2
        out.append(RuleOutcome(
            "imbalance", imb > p.imbalance_limit_pct, round(imb, 1),
            "crit" if imb > crit else "warn", "三相不平衡",
            f"{p.imbalance_limit_pct:g} %", f"{imb:.1f} %",
        ))

    # 4. 振动超标 / 上升
    if s.vib_total is not None:
        warn_limit = p.vib_limit * p.vib_warn_ratio
        out.append(RuleOutcome(
            "vib_over", s.vib_total > p.vib_limit, s.vib_total, "crit", "振动超标",
            f"{p.vib_limit:g} mm/s", f"{s.vib_total:.2f} mm/s",
        ))
        out.append(RuleOutcome(
            "vib_rise", s.vib_total > warn_limit, s.vib_total, "warn", "振动上升",
            f"> {warn_limit:.2f} mm/s", f"{s.vib_total:.2f} mm/s",
        ))

    # 5. 温升速率
    slope = temp_rise_slope(s.temp_history_24h)
    if slope is not None:
        out.append(RuleOutcome(
            "temp_rise", slope > p.temp_rise_limit, slope, "warn", "温升速率偏高",
            f"{p.temp_rise_limit:g} ℃/天", f"{slope:.2f} ℃/天",
        ))

    # 6. 基线偏离（只在运行状态判定）
    if s.operating_state == "running" and s.baseline:
        for rule, metric, dev_pct, value in (
            ("baseline_temp", "temp", p.temp_deviation_pct, s.temp),
            ("baseline_current", "current", p.current_deviation_pct, avg),
            ("baseline_vib", "vib", p.vibration_deviation_pct, s.vib_total),
        ):
            base = s.baseline.get(metric)
            if base and value is not None and base > 0:
                deviation = (value - base) / base * 100
                out.append(RuleOutcome(
                    rule, deviation > dev_pct, round(deviation, 1), "warn", "偏离自身基线",
                    f"{metric}基线 {base:.2f} 偏离>{dev_pct:g}%", f"偏离 {deviation:.1f}%",
                ))
    return out


def decide_level(outcome_level: str, value: float, p: Policy, rule_type: str) -> str:
    return outcome_level
