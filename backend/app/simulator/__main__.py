"""Modbus 模拟器：5 个 RTU-over-TCP 服务端 + 动态数据 + 故障注入。

用法：python -m app.simulator [--host 127.0.0.1]
端口 10500-10504（GW-01..GW-05）。
"""
import asyncio
import math
import sys
import time

from pymodbus import FramerType
from pymodbus.datastore import ModbusDeviceContext, ModbusServerContext, ModbusSparseDataBlock
from pymodbus.server import ModbusTcpServer

from app.core.log import get_logger, setup_logging
from app.simulator import layout as L

log = get_logger("simulator")

UPDATE_INTERVAL_S = 4


def build_gateway_context(gw_no: int) -> tuple[ModbusServerContext, dict]:
    """构造一个网关的从站数据块。返回 (context, blocks)。

    blocks: {slave_id: ModbusSparseDataBlock}，动态刷新用。
    故障：FAULT_TIMEOUT 从站整体缺席；FAULT_EXCEPTION 寄存器有洞。
    """
    devices: dict[int, ModbusDeviceContext] = {}
    blocks: dict[int, ModbusSparseDataBlock] = {}
    now = time.time()
    for i in range(L.MOTORS_PER_GW):
        seq = (gw_no - 1) * L.MOTORS_PER_GW + i + 1
        code = f"M-{seq:03d}"
        prof = make_profile(code)
        sl = L.slaves(seq)

        # 温度 + 三轴振动同从站：温度 @0（×10），振动 @1..3（×10）
        if f"T-{code}-01" not in L.FAULT_TIMEOUT and f"V-{code}-01" not in L.FAULT_TIMEOUT:
            t = prof.temp(now)
            vx, vy, vz = prof.vib(now)
            regs = {0: int(t * 10), 1: int(vx * 10), 2: int(vy * 10), 3: int(vz * 10)}
            block = ModbusSparseDataBlock(regs)
            devices[sl["tv"]] = ModbusDeviceContext(hr=block)
            blocks[sl["tv"]] = block

        # 三相电流从站：@0..2
        cur_sensor = f"C-{code}-02"
        if cur_sensor not in L.FAULT_TIMEOUT:
            ia, ib, ic = prof.amps(now)
            if cur_sensor in L.FAULT_EXCEPTION:
                # 寄存器有洞：只给 0 号，读取 0..2 时命中非法地址
                regs = {0: int(ia)}
            else:
                regs = {0: int(ia), 1: int(ib), 2: int(ic)}
            block = ModbusSparseDataBlock(regs)
            devices[sl["cur"]] = ModbusDeviceContext(hr=block)
            blocks[sl["cur"]] = block

    ctx = ModbusServerContext(devices=devices, single=False)
    return ctx, blocks


_profiles_cache: dict[str, "MotorProfile"] = {}


def make_profile(code: str):
    from app.simulator.profiles import build_profile

    if code not in _profiles_cache:
        _profiles_cache[code] = build_profile(code)
    return _profiles_cache[code]


async def refresh_values(blocks: dict) -> None:
    """按电机画像刷新寄存器（×10 定点整数）。"""
    now = time.time()
    for slave_id, block in blocks.items():
        # 从 slave 反查电机：slave tv = 2n-1 / cur = 2n
        seq = (slave_id + 1) // 2
        code = f"M-{seq:03d}"
        prof = make_profile(code)
        if slave_id % 2 == 1:  # tv 从站
            t = prof.temp(now)
            vx, vy, vz = prof.vib(now)
            block.setValues(0, [int(t * 10), int(vx * 10), int(vy * 10), int(vz * 10)])
        else:  # 电流从站
            ia, ib, ic = prof.amps(now)
            cur_sensor = f"C-{code}-02"
            if cur_sensor in L.FAULT_EXCEPTION:
                block.setValues(0, [int(ia)])
            else:
                block.setValues(0, [int(ia), int(ib), int(ic)])


async def run_gateway(gw_no: int, host: str) -> None:
    port = L.gateway_port(gw_no)
    ctx, blocks = build_gateway_context(gw_no)
    server = ModbusTcpServer(
        ctx,
        framer=FramerType.RTU,
        address=(host, port),
        ignore_missing_devices=True,  # 缺席从站 → 不回包 → 客户端按超时处理
    )
    log.info("gateway simulator up", gateway=f"GW-{gw_no:02d}", addr=f"{host}:{port}", devices=len(blocks))

    async def updater():
        while True:
            await asyncio.sleep(UPDATE_INTERVAL_S)
            try:
                await refresh_values(blocks)
            except Exception as e:
                log.warning("refresh failed", gateway=gw_no, error=str(e))

    task = asyncio.create_task(updater())
    try:
        await server.serve_forever()
    finally:
        task.cancel()


async def main() -> None:
    setup_logging("INFO")
    host = "127.0.0.1"
    if len(sys.argv) > 2 and sys.argv[1] == "--host":
        host = sys.argv[2]
    tasks = []
    for gw_no in range(1, L.GATEWAY_COUNT + 1):
        if gw_no in L.DISABLED_GATEWAYS:
            log.warning("gateway disabled by config", gateway=f"GW-{gw_no:02d}")
            continue
        tasks.append(asyncio.create_task(run_gateway(gw_no, host)))
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
