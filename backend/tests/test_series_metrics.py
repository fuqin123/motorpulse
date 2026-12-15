"""派生指标纯函数测试（ARCHITECTURE 8.3 / 16）。"""
import pytest

from app.modules.series.service import (
    avg_current_of,
    imbalance_pct_of,
    load_pct_of,
    operating_state_of,
    vib_total_of,
)


def test_vib_total_is_rms_of_axes():
    assert vib_total_of(3, 4, 0) == 5.0
    assert vib_total_of(None, None, None) is None
    assert vib_total_of(1.2, None, None) == pytest.approx(1.2)


def test_avg_current_partial_phases():
    assert avg_current_of(10, 20, 30) == 20.0
    assert avg_current_of(10, None, None) == 10.0
    assert avg_current_of(None, None, None) is None


def test_load_pct():
    assert load_pct_of(50, 100) == 50.0
    assert load_pct_of(50, 0) is None
    assert load_pct_of(None, 100) is None


def test_imbalance_needs_all_three_phases():
    # max|I-avg|/avg：10,20,30 → avg 20，max dev 10 → 50%
    assert imbalance_pct_of(10, 20, 30) == pytest.approx(50.0)
    assert imbalance_pct_of(10, None, 30) is None
    assert imbalance_pct_of(0, 0, 0) == 0.0


def test_operating_state_thresholds():
    # 低于停机上限 → 停机
    assert operating_state_of(0.3, 0.5, 30) == "off"
    # 达到运行下限 → 运行
    assert operating_state_of(35, 0.5, 30) == "running"
    # 之间 → 待机
    assert operating_state_of(10, 0.5, 30) == "standby"
    assert operating_state_of(None, 0.5, 30) == "off"
