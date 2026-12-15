"""分区边界与模拟器布局一致性测试。"""
from datetime import datetime, UTC

from app.modules.series.partitions import _partition_bounds, _partition_name
from app.simulator import layout as L
from app.simulator.profiles import motor_spec, build_profile


def test_partition_name_and_bounds():
    d = datetime(2026, 12, 15, tzinfo=UTC)
    assert _partition_name(d) == "motor_samples_202612"
    start, end = _partition_bounds(d)
    assert start == "2026-12-01T00:00:00+00:00"
    assert end == "2027-01-01T00:00:00+00:00"
    # 跨年
    start, end = _partition_bounds(datetime(2026, 12, 31, 23, 59, tzinfo=UTC))
    assert end == "2027-01-01T00:00:00+00:00"


def test_layout_gateway_and_slaves():
    assert L.gateway_no(1) == 1
    assert L.gateway_no(20) == 1
    assert L.gateway_no(21) == 2
    assert L.gateway_no(100) == 5
    assert L.slaves(1) == {"tv": 1, "cur": 2}
    assert L.gateway_port(1) == 10500
    assert L.gateway_port(5) == 10504
    assert L.TOTAL_MOTORS == 100


def test_faults_exist_and_are_deterministic():
    assert "T-M-058-01" in L.FAULT_TIMEOUT
    assert "C-M-071-03" in L.FAULT_EXCEPTION


def test_motor_spec_consistent():
    p1 = motor_spec("M-013")
    p2 = motor_spec("M-013")
    assert p1 == p2  # 确定性
    power, kw, volt, amps = p1
    assert power in ("H", "M", "L")
    assert kw > 0 and amps > 0


def test_anomaly_profiles():
    hot = build_profile("M-013")
    assert hot.anomaly.get("temp") == 91.2  # 演示越限
    stopped = build_profile("M-092")
    assert stopped.stopped
    standby = build_profile("M-034")
    assert standby.standby and not standby.stopped
