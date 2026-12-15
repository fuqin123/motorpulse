# AGENT.md — MotorPulse 2.0 项目记忆

> 供 AI 代理与开发者快速恢复上下文。改动关键决策时同步更新本文件。

## 项目是什么

水泥厂大电机风险监测平台（MotorPulse 2.0）。100 台电机、5 台网关、约 300 个传感器，
15 分钟一轮 Modbus 采集，阈值告警 + 飞书通知。单厂区、单机部署、在线用户 < 10。

- 架构文档（唯一事实源）：`docs/ARCHITECTURE.md`
- UI 原型：`ui_desgin/index.html`（注意目录名拼写就是 `ui_desgin`，是历史遗留，勿改名）
- 开发记录（问题/bug/决策日志）：`docs/DEVLOG.md` — 每次开发必须追加记录

## 一句话架构

React + AntD SPA → nginx → FastAPI(api 进程) → PostgreSQL ← collector 进程（Modbus 轮询、规则判定）⇄ 飞书长连接。
另有一个 **Modbus 模拟器**进程（5 个 RTU-over-TCP 服务端，端口 10500–10504），硬件未到位时提供数据与故障注入。

## 仓库结构

```
backend/          FastAPI + SQLAlchemy(async) + collector + simulator
  app/main.py           api 进程入口 (uvicorn app.main:app)
  app/collector/        collector 进程入口 (python -m app.collector)
  app/simulator/        Modbus 模拟器 (python -m app.simulator)
  app/core/             配置、数据库、安全、日志、依赖注入
  app/modules/          auth/asset/collect/series/alarm/notify/audit/report
  app/shared/           通用 schema（分页、camelCase 基类）
  alembic/              迁移
  scripts/seed.py       演示数据种子（4 区域/13 产线/5 网关/100 电机/~300 传感器/用户/模板/历史样本）
frontend/         React 19 + Vite + AntD 6 + TanStack Router/Query + ECharts
deploy/           docker-compose.yml、Dockerfile、nginx.conf、docker-compose.dev.yml
docs/             ARCHITECTURE.md、DEVLOG.md
```

## 常用命令（本地开发）

```bash
# —— 依赖（uv，装在用户目录，不在 C 盘/系统目录）——
cd backend && uv sync                      # 创建 .venv 并安装依赖
# —— 数据库（Docker，端口 15432 避开常用 5432）——
docker compose -f deploy/docker-compose.dev.yml up -d
# —— 迁移 + 种子 ——
cd backend && uv run alembic upgrade head
cd backend && uv run python -m scripts.seed          # 幂等，可反复执行
# —— 三个进程（三个终端，或后台）——
cd backend && uv run python -m app.simulator         # 模拟器：10500-10504
cd backend && uv run uvicorn app.main:app --reload --port 8000
cd backend && uv run python -m app.collector         # 采集进程
# —— 前端 ——
cd frontend && pnpm install && pnpm dev              # http://localhost:5173，代理 /api → :8000
cd frontend && pnpm build
```

## 环境变量（backend/.env，均已给默认值，本地零配置可跑）

`DATABASE_URL`（postgresql+asyncpg://motorpulse:motorpulse@localhost:15432/motorpulse）、
`SESSION_SECRET`、`FEISHU_APP_ID/FEISHU_APP_SECRET`（空 = mock 模式，通知只落库+日志，不真发）、
`MP_SIM=1`（collector 连模拟器而不是真实网关）、`TZ`。

## 关键约定（违反会造成混乱）

- **模块分层**：router → service → models；跨模块只能调 service，禁止跨模块摸 ORM。
- **命名**：数据库 snake_case，API 请求/响应一律 camelCase（Pydantic `to_camel` 基类 `shared/schema.py`）。
- **时间**：库内 timestamptz 存 UTC，展示按 Asia/Shanghai，前端用 dayjs。
- **路径参数用电机编码**（`/motors/M-001/...`），不用 id。
- **认证**：Cookie `mp_session`（httpOnly）；会话存库（只存 sha256）；角色 admin/engineer/viewer + data_scope all/own。
- **宽度优先事实表**：`motor_samples` 一电机一周期一行宽表，按月分区；`motor_latest` 只有 100 行，列表/矩阵/总览全读它。
- **采集周期墙钟对齐**：槽位 = floor(now/(N*60))；周期 N 分钟可配（settings 表 key='collect'）。
- **告警去重**：同一对象同一规则只允许一条未闭环（partial unique index）；一次网关断连只有一条告警。
- **状态推导**：motor_latest.status 由告警驱动（crit>warn(含确认中)>ok；2 周期无数据=off），三处展示必然一致。

## 当前实现状态（里程碑）

- [x] M1 基础：骨架、登录/会话/用户、桌面+移动布局、主题映射（AntD token 对齐原型 CSS 变量）
- [x] M2 台账与采集：台账 CRUD + Excel 导入、模拟器、collector（轮询/补采/熔断/召测）、采集健康页
- [x] M3 数据与展示：样本/快照/小时汇总、总览/台账/详情/对比分析
- [x] M4 告警闭环：策略模板+继承、规则引擎（含基线偏离）、告警中心、通知（mock 飞书）、审计
- [x] M5 打磨：拓扑、导出 CSV、关注、移动端、100 台模拟验证

已知偏离（详见 DEVLOG）：
1. 前端接口类型为手写 TS（`frontend/src/shared/api/types.ts`），未接 orval 自动生成 — 后端 OpenAPI 已稳定，接 orval 待做。
2. 飞书为 mock 模式开发（无真实凭据）；真实 lark-oapi 长连接代码在 `modules/notify/feishu.py`，配置凭据即启用。
3. 部署镜像构建已验证；生产发布流程未在真实服务器演练。

## 开发纪律（用户要求）

1. 每次开发：遇到的问题与 bug 写入 `docs/DEVLOG.md`（时间、现象、原因、修复）。
2. 每次开发后 git commit（仅本地管理，不 push）；commit message 用中文祈使句，粒度=一个里程碑/主题。
3. **下载永远不进 C 盘**：本机是 Linux，uv 缓存/pnpm store 全在 `~` 下即满足；若未来在 Windows 开发，
   需设 `UV_CACHE_DIR`、pnpm `store-dir`、npm `cache` 到 D 盘等非系统盘位置（见 DEVLOG 2026-12-15）。
4. 数据不要求持久化：PG 数据卷丢了就重新 `seed`，不要为此写数据恢复逻辑。

## 环境速查

- Python 3.12（uv 管理，`.venv/`）；Node 24 + pnpm 12；PostgreSQL 16（docker，端口 15432）
- 模拟器端口：GW-01..05 → 127.0.0.1:10500..10504，帧格式 RTU over TCP
- 默认账号：admin/Admin@123（管理员）、zhang/…（工程师，data_scope=all）、其他见 seed 脚本输出
- 测试：`cd backend && uv run pytest -q`；前端 `pnpm test`（Vitest，覆盖核心组件）
