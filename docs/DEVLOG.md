# MotorPulse 2.0 开发记录

> 按时间倒序追加（最新在上）。每条含：日期、主题、问题/bug 与原因、修复/决策。
> 用户纪律：开发中的问题与 bug 必须记录于此；每次开发后本地 git commit（不 push）。

## 2026-12-15 · 项目启动与全程开发记录

### 生产 Docker 部署实战（2026-12-15 晚，用户现场触发）

用户在当前环境执行 `up -d postgres nginx` 触发 migrate `exit 255`，实际排查出三个部署坑（全部已修复并写进 DEPLOY.md FAQ）：

- [bug] `exec /app/.venv/bin/alembic: no such file or directory` →
  根因：**没有 `.dockerignore`**，`COPY backend/ ./` 把宿主机的 `backend/.venv` 打进镜像，覆盖了
  backend-build 阶段 uv sync 装的 venv；宿主 venv 的脚本 shebang 是
  `#!/home/cat/motorpulse/backend/.venv/bin/python`，容器里不存在 → exec 失败。
  修复：仓库根新增 `.dockerignore`（排除 `.venv`/`node_modules`/`dist`/`.git` 等），重建镜像后迁移正常。
  教训：多阶段构建里"复制应用代码"必须配 .dockerignore，否则宿主虚拟环境必污染镜像。
- [bug] `.env` 里 `WEB_PORT=8180` 不生效，nginx 仍绑 80 →
  原因：compose **变量插值**的 `.env` 默认从项目目录（compose 文件所在的 `deploy/`）读，
  而不是仓库根；`env_file:`（容器内环境变量）才是相对 compose 文件解析到仓库根的。
  修复：所有 compose 命令统一加 `--env-file .env`（DEPLOY.md 全文 27 处已同步）。
  本机 80/8080 均被其他服务占用，最终 WEB_PORT=8180。
- [bug] 改 `POSTGRES_PASSWORD` 后 `password authentication failed` →
  原因：该变量只在**首次 initdb** 生效，旧数据卷密码不变；`--env-file` 后 compose 因环境变化重建了
  postgres 容器（挂同一卷）→ 密码口径错位。修复：`down -v` 清卷，统一口径重新迁移+种子
  （用户已确认数据可丢）。
- [验证] 全套容器部署验收通过：6 服务 Up、nginx:8180 → healthz/readyz OK、admin 登录 200、
  总览数据正常、**召测 M-013 done**（collector 容器 → simulator 容器，host=simulator，真实 Modbus
  RTU 读取，温度 90.4 异常画像生效）。
- [补] 新增 `README.md` 项目说明（架构/快速开始/账号/页面一览/演示要点/采集机制）。

### 部署文档（2026-12-15 傍晚）

- 新增 `docs/DEPLOY.md`：Ubuntu 24.04 Docker 部署（构建/迁移/种子/启动顺序、模拟器与真实网关切换、
  离线 save/load、运维命令）+ Windows 两种方式（Docker Desktop 同款流程；原生 Python/uv/pnpm/PG-zip 全 D 盘方案）。
- [发现] 容器部署的隐藏坑：seed 写入的网关地址是 `127.0.0.1`，只在宿主机直跑 collector 时成立；
  容器网络里必须改成服务名 `simulator`（演示）或真实网关 IP（生产）——文档 1.5 节给了修正 SQL 与重启命令。
- [改进] compose 各服务显式 `image: motorpulse-<服务>:2.0`，镜像名可预期，离线 `docker save/load` 不再依赖
  compose 自动命名（自动名取决于项目目录名，易错）；`docker compose config` 校验通过。

### 收尾（2026-12-15 傍晚）

- [bug] collector 真实周期里告警通知入队崩溃 `'coroutine' object has no attribute 'owner_user_id'` →
  原因：`_alarm_card_payload` 里 `db.get()/db.scalar()` 忘写 `await`（拿到 coroutine 就取属性），
  且第一轮周期告警通知入队失败会中断整个周期收尾 →
  修复：改 async + await db.get；单测补齐；用真实告警回放验证 enqueue 通过。
  教训：SQLAlchemy AsyncSession 所有 IO 方法都必须 await，出错点在"看起来能跑的同步写法"。
- [补] 单元测试 18 例：派生指标（振动总值/平均电流/负载率/不平衡/运行状态阈值）、
  规则引擎（越限/预警余量/过载/不平衡 1.2× 升级/停机跳过/基线偏离仅在运行态判定/温升斜率回归）、
  分区边界（跨年）、模拟器布局与画像确定性。pytest.ini 加 `pythonpath = .`。
- 镜像构建（deploy/Dockerfile 多阶段）已编写；受本机时间预算限制未做完整 docker build 演练，列为待办。

### M5 前端构建与真机验证（2026-12-15 下午）

- [决策] 无系统浏览器可用 → 装 Playwright + Chromium headless 到 `~/tools/pw`（家目录，满足"不进 C 盘"）；
  系统库缺失（libatk 等）且无 sudo → `apt-get download` 下载 deb 解包到 `~/tools/libs`，
  用 `LD_LIBRARY_PATH` 加载；中文字体（fonts-noto-cjk）解包到 `~/.local/share/fonts`。
  巡检脚本 `~/tools/pw/check-mp.cjs`：登录 → 遍历 15 个页面/视口 → 收集控制台错误 + 截图 /tmp/mp-shots。
- [bug] 总览页崩溃 `Rendered more hooks than during the previous render` →
  原因：早退 `if (isLoading) return <Spin/>` 写在了若干 useMemo 之前，加载态切换时 hooks 数量变化 →
  修复：全部 hooks（含 useMemos）置于早退之前；`overview.data` 的取值（kpi/zones）移到早退之后，
  `zones` 用 `overview.data?.zoneHealth ?? []` 放 hook 区供 memo 使用。教训：早退必须考虑 isLoading 与 !data 两种态。
- [bug] 单机详情传感器表 `Cannot read properties of undefined (reading 'toString')` →
  `SensorOut.model_dump()` 又漏了 `by_alias=True`，前端拿到 `register_address` 而 `registerAddress` 为 undefined。
  同类第三次踩坑，已写进 AGENT.md 约定。
- [决策] TanStack Router 布局路由（pathless `id:'app'`）导致 route id 带 `/app` 前缀：
  `useSearch({from})` 需要 id、`nav({to})` 需要路径；reducer 式 search 更新跨路由类型不兼容。
  统一改用 `useNavHref()/useNavSearch()`（href 导航）+ validateSearch 全可选字段（默认值在使用处兜底），
  放弃散点导航的严格 search 类型检查——收益/成本比不划算，记录为已知偏离。
- [bug] Vite 8（Rolldown 内核）不支持对象式 `manualChunks` → 改用 `advancedChunks.groups`（echarts/antd/vendor 分包）。
- [bug] antd 6 弃用警告：Drawer `width`→`size="large"`、Modal `destroyOnClose`→`destroyOnHidden`。
- [bug] dev-proc.sh 的 api 分支没 cd 进 backend，uvicorn 从仓库根启动报 `No module named 'app'`，且被误判为"进程无故死"→
  修复脚本后稳定。教训：进程"莫名消失"先看启动日志最后一行，再怀疑运行期问题。
- [验证] 15/15 页面（含 390px 移动端视口）渲染成功、0 控制台错误；
  总览/台账/单机详情/告警抽屉/采集健康/移动端列表截图核对，数据全部来自真实库与真实采集周期；
  04:00 UTC 周期 298/300 成功（恰好命中两个注入故障点位），T-M-058-01 补采 3/3 次后 expired；
  collector 在真实周期中按去重规则自动创建/恢复/闭环链路告警（A-2409 时间线：triggered→recovered→closed auto_recovered）。

### M1-M4 后端联调（2026-12-15 下午）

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
