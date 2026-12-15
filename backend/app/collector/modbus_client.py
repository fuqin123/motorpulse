"""Modbus 客户端管理与单传感器读取（RTU/TCP 帧可配）。"""
import asyncio
import struct
from dataclasses import dataclass, field

from pymodbus import FramerType
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

from app.core.log import get_logger

log = get_logger("modbus")


@dataclass
class SensorReadResult:
    sensor_id: int
    motor_id: int
    gateway_id: int
    ok: bool = False
    error_type: str = ""  # connect_failed/timeout/no_response/exception/bad_value
    error_msg: str = ""
    channels: dict = field(default_factory=dict)  # temp / current_a.. / vib_x..


class GatewayConnection:
    """每网关一条持久连接。"""

    def __init__(self, gateway_row):
        self.row = gateway_row
        self._client: AsyncModbusTcpClient | None = None

    @property
    def key(self) -> int:
        return self.row.id

    def _new_client(self) -> AsyncModbusTcpClient:
        framer = FramerType.RTU if self.row.framer == "rtu" else FramerType.SOCKET
        return AsyncModbusTcpClient(
            host=self.row.host,
            port=self.row.port,
            framer=framer,
            timeout=3.0,
            retries=0,
            reconnect_delay=0,
        )

    async def connect(self, timeout: float = 3.0) -> bool:
        if self._client is None:
            self._client = self._new_client()
        try:
            return await asyncio.wait_for(self._client.connect(), timeout=timeout)
        except (asyncio.TimeoutError, OSError, Exception):
            await self.close()
            return False

    async def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
        self._client = None

    @property
    def connected(self) -> bool:
        return self._client is not None and getattr(self._client, "connected", False)

    async def read_registers(self, slave_id: int, address: int, count: int, timeout: float) -> list[int]:
        if not self.connected:
            if not await self.connect(timeout):
                raise ConnectionError("connect failed")
        try:
            rr = await asyncio.wait_for(
                self._client.read_holding_registers(address=address, count=count, device_id=slave_id),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            raise TimeoutError("read timeout")
        except (OSError, ConnectionError):
            await self.close()
            raise ConnectionError("connection lost")
        except ModbusException as e:
            raise ValueError(f"modbus exception: {e}") from e
        if rr.isError():
            raise ValueError(f"modbus exception code: {rr.exception_code if hasattr(rr, 'exception_code') else 'unknown'}")
        return list(rr.registers)


def decode_registers(registers: list[int], data_type: str = "u16", byte_order: str = "big") -> list[float]:
    """按类型与字节序解码为原始值（未乘倍率）。"""
    if data_type == "u16":
        return [float(v) for v in registers]
    if data_type == "s16":
        return [float(v - 65536 if v > 32767 else v) for v in registers]
    if data_type in ("u32", "f32"):
        raw = [int(v) for v in registers]
        out = []
        for i in range(0, len(raw) - 1, 2):
            hi, lo = (raw[i], raw[i + 1]) if byte_order == "big" else (raw[i + 1], raw[i])
            word = (hi << 16) | lo
            if data_type == "u32":
                out.append(float(word))
            else:
                out.append(struct.unpack(">f", struct.pack(">I", word))[0])
        return out
    return [float(v) for v in registers]


def channels_for(kind: str, raw: list[float], scale: float) -> dict:
    """按传感器类型把原始寄存器拆到通道（×倍率）。"""
    vals = [round(v * scale, 2) for v in raw]
    if kind == "temperature":
        return {"temp": vals[0]}
    if kind == "current":
        out = {}
        for i, ch in enumerate(("current_a", "current_b", "current_c")):
            if i < len(vals):
                out[ch] = vals[i]
        return out
    if kind == "vibration":
        out = {}
        for i, ch in enumerate(("vib_x", "vib_y", "vib_z")):
            if i < len(vals):
                out[ch] = vals[i]
        return out
    return {}
