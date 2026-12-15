"""模拟器布局：电机序列 → 网关 / 从站 / 寄存器 / 故障。

seed 脚本与本模拟器共用，保证两侧配置一致（单一事实源）。
100 台电机、5 网关（每网关 20 台）、每台 3 传感器（温度+三轴振动同节点、电流独立节点）。
"""
import math

GATEWAY_COUNT = 5
MOTORS_PER_GW = 20
TOTAL_MOTORS = GATEWAY_COUNT * MOTORS_PER_GW  # 100


def gateway_no(seq: int) -> int:
    """电机序号（1 起）→ 网关号（1-5）。"""
    return (seq - 1) // MOTORS_PER_GW + 1


def motor_seq(code: str) -> int:
    return int(code.split("-")[1])


def gateway_port(no: int) -> int:
    return 10500 + no - 1  # GW-01 → 10500


def slaves(seq: int) -> dict[str, int]:
    """温度+振动同从站，电流独立从站（沿用现有系统拓扑）。"""
    return {"tv": seq * 2 - 1, "cur": seq * 2}


def sensor_codes(code: str) -> dict[str, str]:
    seq = motor_seq(code)
    return {
        "temperature": f"T-{code}-01",
        "vibration": f"V-{code}-01",
        "current": f"C-{code}-02",
    }


# ---------------- 故障注入（确定性） ----------------
# timeout: 从站整体缺席（ignore_missing_devices=True → 客户端等超时）
# exception: 从站在但寄存器有洞（非法地址异常码）
FAULT_TIMEOUT = {"T-M-058-01"}
FAULT_EXCEPTION = {"C-M-071-03"}  # 寄存器配置有误：读 500 号寄存器，模拟器不提供

# 完全离线的网关（用于熔断演示，默认不开）
DISABLED_GATEWAYS: set[int] = set()

# ---------------- 电机画像（seed 与模拟器共用） ----------------
# 异常电机（对齐原型 OVERRIDE，用于演示告警链路）
ANOMALIES: dict[str, dict] = {
    "M-013": {"temp": 91.2},
    "M-047": {"vib": 6.1},
    "M-008": {"temp": 78.6, "imbalance": 11.4},
    "M-026": {"temp": 82.6},
    "M-063": {"temp": 83.4},
    "M-081": {"vib": 4.82},
    "M-092": {"stopped": True},
    "M-099": {"stopped": True},
    "M-034": {"standby": True},
    "M-077": {"standby": True},
}

VOLT = {"H": 6000, "M": 690, "L": 380}


def rated_amps_of(kw: float, volt: float) -> float:
    return round(kw * 1000 / (1.732 * volt * 0.88 * 0.94), 1)


class MotorProfile:
    """电机运行画像：额定值、负载基线与各指标当前值。"""

    def __init__(self, code: str, power: str, rated_kw: float, rated_amps: float):
        self.code = code
        self.power = power
        self.rated_kw = rated_kw
        self.rated_amps = rated_amps
        seq = motor_seq(code)
        self.phase = seq * 0.7  # 各电机错相
        an = ANOMALIES.get(code, {})
        self.anomaly = an
        self.base_load = 62.0 + (seq % 17) * 1.3  # 62% ~ 84%
        self.base_temp = 52.0 + (seq * 7 % 13) * 1.6  # 52 ~ 71
        self.base_vib = 1.4 + (seq * 5 % 11) * 0.22  # 1.4 ~ 3.6
        if an.get("temp") is not None:
            self.base_temp = an["temp"] - 0.6
        if an.get("vib") is not None:
            self.base_vib = an["vib"] - 0.05
        self.imbalance = an.get("imbalance", 0.7 + (seq % 9) * 0.55)  # 0.7 ~ 5.1
        self.stopped = bool(an.get("stopped"))
        self.standby = bool(an.get("standby"))

    def load(self, t: float) -> float:
        if self.stopped:
            return 0.0
        if self.standby:
            return 0.0
        return self.base_load + 4 * math.sin(t / 3600 * 2 * math.pi + self.phase)

    def amps(self, t: float) -> tuple[float, float, float]:
        """三相电流。"""
        avg = self.rated_amps * self.load(t) / 100
        if avg <= 0:
            cur = 0.2 if self.stopped else 2.0  # 停机只剩励磁/待机小电流
            return (cur, cur, cur)
        imb = self.imbalance
        ia = avg * (1 + imb / 100 * 0.9)
        ib = avg * (1 - imb / 100 * 0.35)
        ic = avg * (1 - imb / 100 * 0.55)
        noise = 0.006 * avg
        return (
            ia + noise * math.sin(t + self.phase),
            ib + noise * math.sin(t * 1.3 + self.phase),
            ic + noise * math.sin(t * 0.8 + self.phase),
        )

    def temp(self, t: float) -> float:
        if self.stopped:
            return 28.0 + math.sin(t / 900 + self.phase) * 1.2
        v = self.base_temp + 2.2 * math.sin(t / 5400 * 2 * math.pi + self.phase)
        if self.anomaly.get("temp") is not None:
            v = self.anomaly["temp"] + 0.8 * math.sin(t / 1200 + self.phase)  # 持续越限波动
        return max(20.0, v)

    def vib(self, t: float) -> tuple[float, float, float]:
        if self.stopped:
            return (0.1, 0.1, 0.1)
        base = self.base_vib
        if self.anomaly.get("vib") is not None:
            base = self.anomaly["vib"]
        w = 0.12 if self.anomaly.get("vib") is None else 0.3
        return (
            max(0.05, base * 0.72 + w * math.sin(t * 2.1 + self.phase)),
            max(0.05, base * 0.78 + w * math.sin(t * 1.7 + self.phase)),
            max(0.05, base * 0.62 + w * math.sin(t * 1.1 + self.phase)),
        )
