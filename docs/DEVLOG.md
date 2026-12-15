# MotorPulse 2.0 开发记录

> 按时间倒序追加（最新在上）。每条含：日期、主题、问题/bug 与原因、修复/决策。
> 用户纪律：开发中的问题与 bug 必须记录于此；每次开发后本地 git commit（不 push）。

## 2026-12-15 · 项目启动与全程开发记录

### 环境

- 本机 Linux (Ubuntu 24.04, 内核 6.8)，非 Windows；"下载不进 C 盘"约束在 Linux 下的落实方式：
  uv 装到 `~/.local/bin`、虚拟环境在 `backend/.venv`、pnpm store 在 `~/.local/share/pnpm`、
  npm cache 在 `~/.npm`，全部位于家目录。若移植到 Windows 开发，需显式设置
  `UV_CACHE_DIR=D:\dev\cache\uv`、`npm config set cache D:\dev\cache\npm`、
  `pnpm config set store-dir D:\dev\store\pnpm`，并把 `docker` 数据根迁出 C 盘。
- Docker 已有 `postgres:16-alpine` 镜像，直接复用；开发库用 `deploy/docker-compose.dev.yml`
  映射 **15432**（避开本机其他项目的 5432）。
- 安装 uv：环境无 uv，采用官方安装脚本装到用户目录（不污染系统 Python，规避 PEP 668）。

（开发过程条目按里程碑持续追加在下方各小节）

### M1-M4 后端联调（2026-12-15 下午）

- [bug] `app.modules.__init__` 为空导致 `Base.metadata.create_all` 建出 0 张表、迁移里 `relation "motors" does not exist` →
  原因：alembic 迁移依赖 `import app.modules` 注册 ORM 模型，而该包 `__init__.py` 是空文件 →
  修复：在 `__init__.py` 显式导入全部 26 个模型类。教训：元数据注册入口必须有"导入即注册"的聚合层。
- [bug] API 启动失败 `The argument passed to Dialect.has_table() should be a Connection, got AsyncConnection` →
  原因：把 AsyncConnection 直接传给 `MigrationContext.configure()` →
  修复：用 `await conn.run_sync(sync_conn => MigrationContext.configure(sync_conn).get_current_revision())` 判断版本。
- [bug] `pkill -f "uvicorn app.main"` 把执行它的 bash 一起杀掉（命令行里含该模式）→
  修复：写 `scripts/dev-proc.sh` 统一管理进程；pkill 模式放在脚本文件内（脚本自身 cmdline 不含模式）。
  教训：交互式 shell 里 `pkill -f` 的模式永远会匹配到自身命令行。
- [bug] 召测命令一直 `queued`、curl 等 20s 超时，但库里命令早已 done →
  原因：`enqueue_command` 已把 ORM 对象放进 session 身份映射，`_await_command` 里 `db.get(Command, cid)`
  直接命中缓存，永远读到内存里的 `queued`，从不查库 →
  修复：轮询前 `db.expire_all()`。这是 SQLAlchemy 身份映射最经典的坑。
- [bug] `SensorReadResult.__init__() missing 1 required positional argument: 'ok'` → dataclass 必填字段无默认值，
  补 `ok: bool = False`。
- [bug] asset 导入预览接口返回 tuple `(ImportPreview, parsed)`，FastAPI 无法序列化 →
  改为 `{"preview": ..., "payload": ...}`，确认接口回传 payload。
- [决策] pymodbus 3.16 故障注入方式：缺从站 + `ignore_missing_devices=True` → 客户端按超时（timeout）处理；
  从站在但寄存器有洞 → 非法地址异常码（exception）。时间清查后发现 `trace_pdu` 返回 None 不能干净地丢包，
  放弃按请求注入超时的方案。
- [决策] 补采退避 1/3/9 分钟可配（settings 表 collect.retry_backoff_min）；熔断简化为"冷却结束后下个周期整网关重试"，
  与文档"冷却后探测一次成功则继续剩余传感器"略偏，简化理由：100 台 × 15 分钟周期下语义差异不影响指标。
- [bug] APScheduler `command_scan` 执行 4-7s 超过 3s 间隔被反复 skip → max_instances=2 + coalesce + misfire_grace_time=10，
  并在扫描开头清理卡死 60s 以上的 running 命令（进程崩溃遗留）。
- [bug] 台账列表响应混入 snake_case（`zone_id`/`line_id`）→ `model_dump()` 忘带 `by_alias=True`，已修。
- [决策] seed 与模拟器共用 `app/simulator/layout.py` + `profiles.py`（从站分配、额定值、异常电机画像单一事实源），
  避免两侧配置漂移；故障点位对齐原型问题点：T-M-058-01 超时、C-M-071-03 寄存器错误、M-013/M-047 等越限电机。
- [验证] 召测 M-008 全链路 1.7s 返回真实 Modbus 数据（模拟器 RTU over TCP）；故障点位 T-M-058-01 正确报 timeout；
  SLI 接口 24h 窗口 sensorSuccessRate 99.83%。

### 环境与依赖（2026-12-15）

- uv 0.13.15 装到 `~/.local/bin`（家目录，满足"下载不进 C 盘"；Windows 下迁移需设 UV_CACHE_DIR 等，见 AGENT.md）。
- 关键依赖锁定：FastAPI 0.168.1、SQLAlchemy 2.1.10、pydantic 2.14.4、pymodbus 3.16.3、APScheduler 3.11.3、
  lark-oapi 1.9.0、alembic 1.20.1、asyncpg 0.32.0 —— 与 ARCHITECTURE.md v1.1 的版本表一致。
- pymodbus 3.16 API 落地记录：客户端 `AsyncModbusTcpClient(host, framer=FramerType.RTU, port=…)`；
  读寄存器 `read_holding_registers(address, count=, device_id=)`（参数名是 device_id 不是 slave）；
  服务端 `ModbusTcpServer(context, framer=, address=)` + `serve_forever()`；
  `ModbusServerContext(devices={slave: ModbusDeviceContext(hr=block)}, single=False)`；
  ModbusServerContext 已标记 deprecated（4.x 将换 SimDevice），本期继续用，升级 4.x 时改造。
- PostgreSQL 16-alpine 复用本机已有镜像，容器名 motorpulse-pg，端口 15432。
