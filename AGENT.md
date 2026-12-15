# AGENT.md — MotorPulse 2.0 项目记忆

> 供 AI 代理与开发者快速恢复上下文。改动关键决策时同步更新本文件。

## 项目是什么

水泥厂大电机风险监测平台（MotorPulse 2.0）。100 台电机、5 台网关、约 300 个传感器，
15 分钟一轮 Modbus 采集，阈值告警 + 飞书通知。单厂区、单机部署、在线用户 < 10。

- 架构文档（唯一事实源）：`docs/ARCHITECTURE.md`
- 部署文档（Ubuntu Docker / Windows）：`docs/DEPLOY.md`
- UI 原型：`ui_desgin/index.html`（目录名拼写就是 `ui_desgin`，历史遗留，勿改名）
- 开发记录（问题/bug/决策日志）：`docs/DEVLOG.md` — 每次开发必须追加记录

## 一句话架构

React + AntD SPA → nginx → FastAPI(api 进程) → PostgreSQL ← collector 进程（Modbus 轮询、规则判定）⇄ 飞书长连接。
另有一个 **Modbus 模拟器**进程（5 个 RTU-over-TCP 服务端，127.0.0.1:10500–10504），提供动态数据与确定性故障注入。

## 仓库结构

```
backend/          FastAPI + SQLAlchemy(async) + collector + simulator（uv 管理）
  app/main.py           api 进程入口 (uvicorn app.main:app --port 8000)
  app/collector/        collector 进程入口 (python -m app.collector)
  app/simulator/        Modbus 模拟器 (python -m app.simulator)；layout.py/profiles.py 与 seed 共用
  app/core/             配置、数据库、安全、日志、依赖注入
  app/modules/          auth/asset/collect/series/alarm/notify/audit/report
  alembic/              迁移（0001 全量建表，motor_samples 按月分区）
  scripts/seed.py       演示种子（4 区域/13 产线/5 网关/100 电机/300 传感器/用户/模板/历史数据/演示告警）
frontend/         React 19 + Vite 8(Rolldown) + AntD 6 + TanStack Router/Query + ECharts 6（pnpm）
deploy/           Dockerfile(多阶段)、docker-compose.yml(生产)、docker-compose.dev.yml(开发 PG)、nginx.conf
scripts/dev-proc.sh  开发进程管理：restart/stop/status（api/collector/simulator）
docs/             ARCHITECTURE.md、DEPLOY.md、DEVLOG.md
```

## 常用命令（本地开发）

```bash
# —— 依赖 ——
cd backend && uv sync                      # 后端
cd frontend && pnpm install                # 前端
# —— 数据库（Docker，端口 15432）——
docker compose -f deploy/docker-compose.dev.yml up -d
# —— 迁移 + 种子 ——
cd backend && uv run alembic upgrade head
cd backend && uv run python -m scripts.seed          # --force 重置；幂等
# —— 三个进程（或 scripts/dev-proc.sh restart 一键）——
scripts/dev-proc.sh restart                # simulator + api + collector
# —— 前端 ——
cd frontend && pnpm dev                    # http://localhost:5173，代理 /api → :8000
cd frontend && pnpm build                  # tsc --noEmit + vite build
```

## 环境变量（backend/.env，全有默认值，本地零配置可跑）

`DATABASE_URL`（localhost:15432）、`SESSION_SECRET`、`FEISHU_APP_ID/FEISHU_APP_SECRET`
（空 = **mock 模式**：通知落库+日志不真发）、`TZ`。模板见 `.env.example`。

## 关键约定（违反会造成混乱）

- **模块分层**：router → service → models；跨模块调用走 service。
- **命名**：库内 snake_case，API 一律 camelCase（Pydantic `to_camel` 基类）。
  ⚠ 手动 `model_dump()` 必须带 `by_alias=True`（已两次踩坑，见 DEVLOG）。
- **时间**：库内 timestamptz UTC，展示 Asia/Shanghai（前端 dayjs.tz）。
- **路径参数用电机编码**（`/motors/M-001/...`）。
- **认证**：Cookie `mp_session`；角色 admin/engineer/viewer + data_scope all/own；后端逐接口校验。
- **宽表事实**：`motor_samples` 月分区宽表；`motor_latest` 100 行，列表/矩阵/总览只读它。
- **周期墙钟对齐**：槽位 = floor(now/(N*60))；周期在 settings 表 key='collect'。
- **告警去重**：partial unique index 保证同对象同规则一条未闭环；网关断连只一条告警。
- **状态推导**：motor_latest.status 由告警驱动 + 2 周期无数据=off（`series.service.refresh_latest_status`）。
- **seed 与模拟器共用** `app/simulator/layout.py`+`profiles.py`（从站/额定值/异常画像单一事实源）。
- **模拟器故障注入**：缺从站+ignore_missing_devices → 客户端超时；寄存器有洞 → Modbus 异常码。

## 前端注意事项

- TanStack Router 布局路由 id 前缀是 `/app/...`：`useSearch({from})` 用 **id**（'/app/motors'），`nav({to})` 用 **路径**（'/motors'）。
  跨页跳转统一用 `useNavHref()`/`useNavSearch()`（app/router.tsx），避免严格 search 类型纠缠。
- validateSearch 返回全部可选字段（默认值在使用处兜底）。
- Vite 8 是 Rolldown 内核：分包用 `advancedChunks`（对象式 manualChunks 已不支持）。
- 主题 token 映射在 `styles/theme.ts`（对齐原型 CSS 变量）；密度切换 compactAlgorithm + localStorage。

## 当前实现状态（里程碑）

- [x] M1 基础：骨架、登录/会话/用户、桌面+移动布局、主题映射
- [x] M2 台账与采集：台账 CRUD + Excel 导入、模拟器、collector（轮询/补采/熔断/召测）、采集健康页
- [x] M3 数据与展示：样本/快照/小时汇总、总览/台账/单机详情/对比分析
- [x] M4 告警闭环：策略模板+继承、规则引擎（含基线偏离）、告警中心、通知（mock 飞书）、审计
- [x] M5 打磨：拓扑、导出、关注、移动端、100 台模拟验证（真实周期 298/300 成功、7.2 秒/轮）

已知偏离（详见 DEVLOG）：
1. 前端接口类型为手写 TS（`shared/api/types.ts`），未接 orval 自动生成 — 待做。
2. 飞书为 mock 模式开发（无真实凭据）；真实 lark-oapi 代码在 `modules/notify/feishu.py`，配置凭据即启用。
3. 熔断简化为"冷却后下个周期整网关重试"，与文档"探测一次成功则继续剩余传感器"略偏。
4. 页面渲染验证用 Playwright headless Chromium（工具装在 ~/tools/pw，与仓库无关）。

## 开发纪律（用户要求）

1. 每次开发：遇到的问题与 bug 写入 `docs/DEVLOG.md`（时间、现象、原因、修复）。
2. 每次开发后 git commit（仅本地管理，不 push）；message 中文祈使句，粒度=一个里程碑/主题。
3. **下载永远不进 C 盘**：本机是 Linux，uv/pnpm/字体/Playwright 缓存全在 `~` 下即满足；
   若在 Windows 开发，须设 `UV_CACHE_DIR`、pnpm `store-dir`、npm `cache` 到非系统盘（见 DEVLOG 2026-12-15）。
4. 数据不要求持久化：PG 数据卷丢了就重新 `seed`，不要写数据恢复逻辑。

## 环境速查

- Python 3.12（uv，`backend/.venv`）；Node 24 + pnpm 12；PostgreSQL 16（docker motorpulse-pg，端口 15432）
- 模拟器端口：GW-01..05 → 127.0.0.1:10500..10504（RTU over TCP）
- 默认账号：admin/Admin@123（管理员）、zhang/Zhang@123、li/Li@12345、wang/Wang@1234、chen/Chen@1234（工程师）、guest/Guest@123（只读）
- 故障注入点位：T-M-058-01 超时（从站缺席）、C-M-071-03 异常码（寄存器洞）；异常电机 M-013/M-047/M-008/M-026/M-063/M-081，停机 M-092/M-099，待机 M-034/M-077
