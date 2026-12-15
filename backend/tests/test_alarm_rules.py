"""规则引擎判定测试（表驱动：越限、级别升级、基线偏离、停机跳过）。"""
from app.modules.alarm.rules import MotorSnapshot, Policy, evaluate_condition_rules, temp_rise_slope


def make_policy(**over) -> Policy:
    p = Policy()
    for k, v in over.items():
        setattr(p, k, v)
    return p


def base_snapshot(**over) -> MotorSnapshot:
    s = MotorSnapshot(
        rated_current_a=100,
        off_current_max_a=0.5,
        running_current_min_a=30,
        temp=60, current_a=50, current_b=50, current_c=50,
        vib_x=1.0, vib_y=1.0, vib_z=1.0, vib_total=1.73,
        operating_state="running",
    )
    for k, v in over.items():
        setattr(s, k, v)
    return s


def outcomes_by_rule(outcomes):
    return {o.rule_type: o for o in outcomes}


def test_normal_motor_has_no_breach():
    out = evaluate_condition_rules(base_snapshot(), make_policy())
    assert not any(o.breaching for o in out)


def test_temp_over_breach_and_warn_margin():
    p = make_policy(temp_limit=85, temp_warn_margin=6)
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(temp=86), p))
    assert out["temp_over"].breaching and out["temp_over"].level == "crit"
    assert out["temp_warn"].breaching and out["temp_warn"].level == "warn"
    # 82℃：接近上限（>79）但未越限
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(temp=82), p))
    assert not out["temp_over"].breaching
    assert out["temp_warn"].breaching


def test_overload_rule():
    p = make_policy(current_base_factor=1.0, overload_deviation_pct=10)
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(current_a=120, current_b=120, current_c=120), p))
    # avg 120 > 100×1.1 → 越限
    assert out["overload"].breaching
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(current_a=105, current_b=105, current_c=105), p))
    assert not out["overload"].breaching


def test_imbalance_warn_and_crit_escalation():
    p = make_policy(imbalance_limit_pct=10)
    # 不平衡 20%：> 10% 且 > 1.2×10 → crit
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(current_a=60, current_b=50, current_c=50), p))
    assert out["imbalance"].breaching and out["imbalance"].level == "crit"
    # 不平衡 12%：> 10% 但 ≤ 1.2×10 → warn
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(current_a=56, current_b=50, current_c=44), p))
    assert out["imbalance"].breaching and out["imbalance"].level == "warn"


def test_vibration_rules():
    p = make_policy(vib_limit=4.5, vib_warn_ratio=0.9)
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(vib_total=5.0), p))
    assert out["vib_over"].breaching and out["vib_over"].level == "crit"
    assert out["vib_rise"].breaching and out["vib_rise"].level == "warn"
    # 4.2：仅预警
    out = outcomes_by_rule(evaluate_condition_rules(base_snapshot(vib_total=4.2), p))
    assert not out["vib_over"].breaching and out["vib_rise"].breaching


def test_off_motor_skips_all_condition_rules():
    out = evaluate_condition_rules(base_snapshot(temp=95, operating_state="off"), make_policy())
    assert out == []


def test_baseline_deviation_only_when_running_with_baseline():
    p = make_policy(temp_deviation_pct=8)
    snap = base_snapshot(temp=60, baseline={"temp": 50})
    out = outcomes_by_rule(evaluate_condition_rules(snap, p))
    assert out["baseline_temp"].breaching  # (60-50)/50 = 20% > 8%
    # 非运行状态不判
    snap.operating_state = "standby"
    out = outcomes_by_rule(evaluate_condition_rules(snap, p))
    assert "baseline_temp" not in out
    # 无基线不判
    snap = base_snapshot(temp=60, baseline={})
    out = outcomes_by_rule(evaluate_condition_rules(snap, p))
    assert not any(r.startswith("baseline_") for r in out)


def test_temp_rise_slope_regression():
    # 线性上升每天 2℃（每样本 15 分钟 → 斜率×96）
    hist = [50 + i * (2 / 96) for i in range(96)]
    slope = temp_rise_slope(hist)
    assert slope == pytest_approx(2.0)
    assert temp_rise_slope([50] * 8) == 0.0
    assert temp_rise_slope([50] * 5) is None  # 样本不足


def pytest_approx(v):
    import pytest

    return pytest.approx(v, rel=0.01)
