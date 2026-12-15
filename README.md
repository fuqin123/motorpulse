# MotorPulse 2.0 · 大电机风险监测平台

水泥厂大电机风险监测：**100 台电机 · 5 台网关 · 约 300 个传感器**，15 分钟一轮 Modbus 采集，
阈值/基线告警 + 飞书通知，单机部署，厂内网运行。

```
[传感器/变频器] --LoRa--> [网关×5] --Modbus RTU over TCP--> [collector 采集进程]
                                                                ⇄ 长连接 ⇄ [飞书开放平台]
[浏览器 桌面/手机] --> [nginx] --> [api 进程 FastAPI] --> [PostgreSQL]
        ↑ 另有 [Modbus 模拟器]：5 个 RTU-over-TCP 服务端，硬件未到位时供数与故障注入
```

| 层 | 技术 |
|---|---|
| 前端 | React 19 · Vite 8 · AntD 6 · TanStack Router/Query · ECharts 6 · TypeScript strict |
| 后端 | Python 3.12 · FastAPI · SQLAlchemy 2 (async) · Alembic · APScheduler · pymodbus 3 · pwdlib(argon2id) |
| 数据库 | PostgreSQL 16（样本宽表按月分区，原始数据保留 180 天） |
| 通知 | 飞书企业自建应用（长连接 + 卡片）；未配置凭据时为 mock 模式（落库不真发） |
| 部署 | Docker Compose（nginx / api / collector / simulator / postgres） |

## 文档

| 文档 | 内容 |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | 技术选型与架构设计（唯一事实源：模块划分、数据模型、规则引擎、API 清单） |
| [`docs/DEPLOY.md`](docs/DEPLOY.md) | 部署文档：Ubuntu 24.04 Docker 部署、Windows 两种部署方式、FAQ |
| [`docs/DEVLOG.md`](docs/DEVLOG.md) | 开发记录：问题 / bug / 决策日志 |
| `AGENT.md` | 项目记忆：给 AI 代理与开发者的约定、坑位、命令速查 |

## 快速开始

### 方式一：Docker（生产 / 演示，推荐）

前置：Ubuntu 24.04（或 Windows Docker Desktop）+ Docker Compose v2。**详细步骤见 [`docs/DEPLOY.md`](docs/DEPLOY.md)**。

```bash
cd /opt/motorpulse                     # 仓库根
cp .env.example .env                   # 改 POSTGRES_PASSWORD、SESSION_SECRET、（可选）WEB_PORT

docker compose --env-file .env -f deploy/docker-compose.yml build
docker compose --env-file .env -f deploy/docker-compose.yml up -d postgres
docker compose --env-file .env -f deploy/docker-compose.yml run --rm migrate                 # 迁移
docker compose --env-file .env -f deploy/docker-compose.yml run --rm migrate python -m scripts.seed   # 演示种子（可选）
docker compose --env-file .env -f deploy/docker-compose.yml up -d

# 无硬件演示：让采集进程连内置模拟器（容器网络内）
docker compose --env-file .env -f deploy/docker-compose.yml exec postgres \
  psql -U motorpulse -c "update gateways set host='simulator';"
docker compose --env-file .env -f deploy/docker-compose.yml restart collector
```

浏览器打开 `http://<主机IP>`（端口 `.env` 里 `WEB_PORT`，默认 80）→ `admin / Admin@123`。

### 方式二：本地开发

```bash
# 数据库（Docker，端口 15432）
docker compose -f deploy/docker-compose.dev.yml up -d

# 后端
cd backend && uv sync
uv run alembic upgrade head
uv run python -m scripts.seed                     # 幂等演示数据（--force 重置）
# 三个进程（三个终端）：
uv run python -m app.simulator                    # 模拟器 127.0.0.1:10500-10504
uv run uvicorn app.main:app --reload --port 8000  # api
uv run python -m app.collector                    # 采集进程
# 或一键： ../scripts/dev-proc.sh restart

# 前端
cd frontend && pnpm install && pnpm dev           # http://localhost:5173，/api 代理到 :8000
```

### 测试

```bash
cd backend && uv run pytest -q        # 18 例：派生指标 / 规则引擎 / 分区 / 模拟器布局
cd frontend && pnpm typecheck         # tsc --noEmit（strict）
```

## 默认账号（seed 写入）

| 工号 | 密码 | 角色 |
|---|---|---|
| `admin` | `Admin@123` | 系统管理员（全部权限） |
| `zhang` / `li` / `wang` / `chen` | `Zhang@123` / `Li@12345` / `Wang@1234` / `Chen@1234` | 设备工程师（认领/闭环/召测） |
| `guest` | `Guest@123` | 只读 |

## 页面一览

监测总览（KPI/区域健康/优先告警/规则分布/闭环漏斗/电机矩阵）· 电机台账（筛选/排序/召测）·
单机详情（趋势+阈值线/三轴振动/同产线对比/传感器点位/生效策略）· 告警中心（抽屉详情+时间线+
认领/闭环/转派）· 对比分析（散点/热力/功率对比）· 采集健康（SLI/网关熔断/周期甘特/补采队列）·
设备与链路（拓扑）· 策略与阈值（模板+影响预览+采集/通知设置+审计）· 我的（账号/关注/用户管理）。
桌面/手机同一套路由，<900px 自动切换移动布局。

## 演示要点（验收时可展示）

- **故障注入**（模拟器确定性内置）：`T-M-058-01` 从站超时、`C-M-071-03` 寄存器异常 →
  采集健康页可见补采队列与失败明细；成功率 ≈ 99.5%+。
- **告警链路**：`M-013`(温度 91℃)/`M-047`(振动 6.1) 触发严重告警；`M-008` 三相不平衡 11.4% 触发预警
  （>1.2× 升级为严重）；`M-092`/`M-099` 停机、`M-034`/`M-077` 待机（运行状态电流阈值判定）。
- **闭环闭环**：链路类告警恢复自动闭环；预警连续 2 周期恢复自动闭环（已认领的等人工）；
  严重告警必须填处理措施人工闭环；闭环后 30 分钟冷却不重复建单。
- **通知**：未配飞书凭据 = mock（通知落库 + 卡片内容可查）；配置 `.env` 凭据即真发。

## 采集周期说明

- 周期默认 15 分钟，墙钟对齐（:00/:15/:30/:45），可在"策略与阈值 → 采集设置"改 1–120 分钟；
- 失败点位自动进入补采队列（退避 1/3/9 分钟，最多 3 次），补回写原槽位；
- 网关连续 5 次连接失败熔断 60 秒，熔断期间整网关只生成一条"网关离线"告警；
- collector 有单实例锁（PostgreSQL advisory lock），重复启动自动退出。
