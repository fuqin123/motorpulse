# MotorPulse 2.0 技术选型与架构设计

> v1.1 · 2026-12-15 · 配套原型：[`ui_desgin/index.html`](../ui_desgin/index.html)
>
> 文中依赖版本为 2026-12-15 查询到的最新稳定版，落地时以锁文件为准。

**一句话架构**：React + Ant Design 单页应用 → nginx → FastAPI → PostgreSQL ← collector 进程（Modbus 轮询网关、规则判定）⇄ 飞书长连接。

**v1.1 变更**（依据对现有测试系统 v0.7.3 的调研，事实部分见附录 A）：

- 设备模型改为"传感器 = 从站 + 寄存器块"，每轮约 300 次块读；网关为 Modbus RTU over TCP（端口 10123），帧格式与端口按网关配置。
- 振动按三轴存储，总值为三轴均方根；运行状态沿用现有系统的电流阈值判定（停机 / 待机 / 运行）。
- 规则引擎补上"偏离自身基线"；告警分为链路类与电机状态类，闭环规则不同；一次网关断连只生成一条告警。
- 通知增加级别开关和"触发到发出 ≤ 1 分钟"的延迟目标；采集健康指标给出明确定义。
- 网关连接失败、传感器无响应属于现场硬件与网络问题，本方案不展开。

---

## 1. 背景与约束

| 项 | 内容 |
|---|---|
| 产品 | MotorPulse 大电机风险监测平台（水泥厂场景） |
| 现状 | 已有两台电机的测试系统在运行（FastAPI + Vue 3，v0.7.3，2026-10-26 起试点），采集、阈值告警、飞书长连接链路已跑通，详见附录 A |
| 规模 | 100 台电机、5 台网关（每网关 20 台）、约 300 个传感器（每台 3 个：温度、三相电流、三轴振动，共约 700 个寄存器） |
| 采集 | 周期 15 分钟（可配 1–120 分钟），每轮约 300 次块读 |
| 用户 | 同时在线 < 10 人；桌面端 + 手机响应式 |
| 硬约束 | 后端 Python（不用 Java）；部署 Ubuntu 24.04；厂内网，可访问外网；可用 Docker |
| 范围说明 | 网关连接失败、传感器无响应属于现场硬件与网络问题，本方案不展开；系统侧只负责准确记录、按时补采、不产生告警风暴 |

已确认的决策：

| 决策点 | 结论 |
|---|---|
| 后端 | Python（现有系统即 FastAPI，可延续） |
| 前端 | React + Ant Design（现有系统为 Vue 3，前端重写） |
| 数据库 | 无既有标准 → PostgreSQL |
| 账号 | 自建账号（管理员建号，工号 + 密码）；现有系统无登录 |
| 移动端 | 响应式 Web，同一套 SPA；不做离线缓存 |
| 通知 | 仅飞书（自建应用机器人，长连接） |
| 策略变更 | 无审批流、无二次确认，只记审计日志 |
| 数据保留 | 原始数据 180 天 |
| 台账来源 | Excel 导入 + 页面手工维护 |
| 备份 | 本期不纳入 |
| 浏览器 | 仅支持现代 Chrome / Edge |
| 范围 | 单厂区；采集服务在本项目范围内 |
| 运行状态 | 沿用现有系统做法，按电流阈值判定停机 / 待机 / 运行 |

未明确回答、按默认处理的项（如有异议请指出）：

| 决策点 | 默认结论 |
|---|---|
| 告警闭环 | 沿用现有系统的行为：链路类告警恢复后自动闭环；电机状态类预警恢复正常后自动闭环（已认领的等人工闭环）；严重告警必须人工填写措施闭环 |
| 权限模型 | 角色 + "我的 / 全部"两个视图，不按设备区分可见范围 |
| 历史数据 | 现有系统约 50 天的两台电机试点数据默认不迁移，需要时用一次性脚本导入 |

**数据量测算**（决定架构取向）：

- 写入：每轮约 100 行样本（每台一行宽表），每天 96 轮约 9,600 行，每年约 350 万行；180 天约 173 万行、含索引约 300–500 MB。
- 读取：不到 10 人，数据 15 分钟才变一次。
- 结论：这是**可靠性与可运维性**问题，不是高并发或大数据问题。

---

## 2. 架构原则

1. **模块化单体**：一个代码库、两个常驻进程（`api`、`collector`）、一个 PostgreSQL。
2. **数据库是唯一事实源**：配置、周期状态、补采队列、召测命令、通知队列全部落库，任一进程重启后都能从库恢复。
3. **不为规模过度设计**：不引入微服务、消息队列、Redis、时序数据库、Kubernetes、WebSocket；"实时"用轮询解决。
4. **端到端类型安全**：FastAPI 产出 OpenAPI → 自动生成前端类型与请求 hooks。
5. **配置驱动**：传感器、阈值、周期、通知规则都是数据，改配置不改代码，下一周期生效。
6. **自监控内建**：采集健康本身就是产品功能（SLI、周期耗时、补采、传感器健康），另有进程心跳与健康检查。

---

## 3. 总体拓扑

```
[传感器 / 变频器] --LoRa--> [网关 x5] --Modbus RTU over TCP（现有网关端口 10123，可配）--> [collector 进程]
                                                                                 |  ⇄ WebSocket 长连接 ⇄ [飞书开放平台]
[浏览器：桌面 / 手机] --HTTP(S)--> [nginx：SPA 静态资源 + /api 反向代理] --> [api 进程 FastAPI]
                                                                                 |                         |
                                                                                 +------> [PostgreSQL] <----+
```

| 层 | 组件 | 职责 |
|---|---|---|
| 现场层 | 传感器 / 变频器 | 温度、三相电流、三轴振动（市电供电的 LoRa 节点） |
| 传输层 | LoRa（470 MHz，SF7，125 kHz）→ 网关 ×5 | 网关对上提供 Modbus 透传（现有为 RTU 帧 over TCP） |
| 平台层 | `collector` 进程 | 轮询、补采、熔断、召测、规则判定、飞书通知 |
| 数据层 | PostgreSQL | 配置、样本、快照、告警、审计 |
| 应用层 | nginx + `api` 进程 + React SPA | 桌面端与移动端共用一套前端 |
| 外部 | 飞书开放平台 | 长连接：发送卡片、接收按钮回调 |

网络要求：

- `collector` → 网关：TCP（现有为 10123 端口，厂区局域网）。
- `collector` / `api` → 飞书：出网 443 到 `open.feishu.cn`（长连接模式不需要公网回调地址）。
- 浏览器 → nginx：80 / 443（厂内网或 VPN）。
- 服务器开启 NTP 时间同步。

---

## 4. 技术选型

### 4.1 后端

| 类别 | 选型 | 当前版本 | 说明 |
|---|---|---|---|
| 语言 | Python 3.12 | — | 与 Ubuntu 24.04 系统版本一致，库兼容性最稳 |
| Web 框架 | FastAPI | 0.168 | 自动生成 OpenAPI 3.1，Pydantic 校验；现有系统同框架 |
| 校验 / 配置 | Pydantic v2 + pydantic-settings | 2.14 | |
| ASGI 服务器 | Uvicorn | — | 2 个 worker 足够 |
| ORM / 迁移 | SQLAlchemy 2.x（async）+ Alembic | 2.1 | 驱动 asyncpg |
| 数据库 | PostgreSQL 16 | — | Ubuntu 24.04 自带；镜像 `postgres:16` |
| 调度 | APScheduler 3.x（AsyncIOScheduler） | 3.11 | 4.x 仍为预发布，不采用 |
| Modbus | pymodbus 3.x | 3.16 | 异步客户端，支持 RTU / TCP 两种帧格式；现有系统同库，读写与解码代码可参考 |
| 飞书 | lark-oapi | 1.9 | 官方 SDK；支持 WebSocket 长连接与卡片回调（`card.action.trigger`）；现有系统已用长连接；2.0 仍为 dev，不采用 |
| 密码哈希 | pwdlib[argon2] | — | argon2id |
| Excel | openpyxl | — | 导入解析与导出 |
| 日志 | structlog | — | JSON 结构化日志 |
| 工程化 | uv、Ruff、mypy、pytest、testcontainers、pre-commit | — | |

### 4.2 前端

| 类别 | 选型 | 当前版本 | 说明 |
|---|---|---|---|
| 框架 | React + TypeScript（strict） | 19.3 | |
| 构建 | Vite | 8.4 | 构建机使用 Node 22 LTS 或更新 |
| UI 组件 | Ant Design + @ant-design/icons | 6.7 | Design Token 映射原型配色；CSS 变量模式便于主题与密度切换 |
| 图表 | Apache ECharts | 6.1 | 按需引入 |
| 路由 | TanStack Router | 1.171 | 类型安全路由；筛选条件放进 URL（search params） |
| 服务端状态 | TanStack Query | 5.108 | 轮询、缓存、失效 |
| 接口客户端 | openapi-fetch + orval | — | 由 OpenAPI 生成类型、请求函数与 Query hooks |
| 客户端状态 | Zustand | — | 只管 UI 偏好（密度、抽屉开关） |
| 表单 | Ant Design Form + Zod | — | Zod 用于导入校验与复杂校验 |
| 日期 | dayjs | — | antd 自带依赖，不额外引入日期库 |
| 测试 | Vitest + Testing Library；Playwright（端到端，可选） | — | |
| 规范 | ESLint 9（flat config）+ Prettier + Husky / lint-staged | — | |

### 4.3 基础设施

| 类别 | 选型 | 说明 |
|---|---|---|
| 部署 | Docker Compose（Ubuntu 24.04） | 服务：nginx、api、collector、postgres |
| 反向代理 | nginx | 同一容器托管 SPA 静态资源与 `/api` 反向代理 |
| 镜像 | `python:3.12-slim`、`node:22`（构建阶段）、`nginx:alpine` | |
| 包管理 | uv（Python）、pnpm（前端） | |

### 4.4 明确不采用的技术及原因

| 技术 | 不采用的原因 |
|---|---|
| 微服务 | 规模小、团队小，拆分只增加运维成本 |
| 消息队列（Kafka / RabbitMQ）、Celery、Redis | 每轮只有约 300 次读取且要求每网关串行，数据库表作队列足够，少一个中间件 |
| 时序数据库（TimescaleDB / TDengine / InfluxDB） | 每年 350 万行，PostgreSQL 分区表绰绰有余；将来需要时可在同一 PostgreSQL 上启用 TimescaleDB 扩展 |
| WebSocket / SSE | 数据 15 分钟一轮，轮询最简单，nginx 配置零成本 |
| JWT | 服务端会话可即时吊销（禁用账号立刻生效），不需要刷新令牌 |
| GraphQL | 接口面固定，REST + OpenAPI 已满足类型安全 |
| Kubernetes / 双机热备 | 本期单机部署 |

---

## 5. 代码仓库结构

```
motorpulse/
├── backend/
│   ├── pyproject.toml            # uv 管理依赖
│   ├── alembic/                  # 数据库迁移
│   ├── app/
│   │   ├── main.py               # FastAPI 入口（api 进程）
│   │   ├── collector/__main__.py # 采集进程入口
│   │   ├── core/                 # 配置、数据库、安全、日志
│   │   ├── modules/
│   │   │   ├── auth/             # 账号、会话、权限、飞书绑定
│   │   │   ├── asset/            # 区域、产线、电机、网关、传感器、导入
│   │   │   ├── collect/          # 周期、轮询、补采、熔断、召测
│   │   │   ├── series/           # 样本、快照、小时汇总、基线、保留策略
│   │   │   ├── alarm/            # 策略模板、规则判定、生命周期、升级
│   │   │   ├── notify/           # 飞书客户端、卡片、送达记录
│   │   │   ├── audit/            # 审计日志
│   │   │   └── report/           # 总览与分析聚合、导出
│   │   └── shared/               # 通用 schema、分页、错误码
│   └── tests/
├── frontend/
│   └── src/
│       ├── app/                  # 路由、Providers、桌面 / 移动两套布局
│       ├── pages/                # 路由级页面
│       ├── features/             # 按领域组织：生成 hooks、组件、状态
│       ├── components/           # 通用组件（图表、矩阵、拓扑、甘特）
│       ├── shared/               # 接口客户端、hooks、工具
│       ├── styles/               # 主题 token、全局样式
│       └── openapi/              # orval 生成产物
├── deploy/
│   ├── docker-compose.yml
│   ├── Dockerfile
│   └── nginx.conf
├── ui_desgin/                    # 现有原型
└── docs/
```

后端模块内部约定：`models.py`（SQLAlchemy）、`schemas.py`（Pydantic）、`service.py`（业务逻辑）、`router.py`（接口），collector 侧的任务放在 `worker.py`。依赖方向为 router → service → models；跨模块只能调用对方的 `service`，禁止跨模块访问 ORM 模型。

---

## 6. 后端模块划分

| 模块 | 职责 | 运行进程 | 关键表 |
|---|---|---|---|
| `auth` | 登录、会话、角色权限、用户管理、飞书账号绑定 | api | `users`、`sessions`、`login_audit`、`user_follows` |
| `asset` | 区域 / 产线 / 电机 / 网关 / 传感器维护与 Excel 导入 | api | `zones`、`lines`、`motors`、`gateways`、`sensors` |
| `collect` | 周期调度、轮询、补采、熔断、召测、周期统计 | collector | `cycles`、`gateway_cycle_stats`、`retries`、`commands`、`sensor_status`、`read_failures` |
| `series` | 样本写入、最新快照、小时汇总、基线、保留策略 | collector 写、api 读 | `motor_samples`、`motor_latest`、`sample_hourly`、`motor_baselines` |
| `alarm` | 策略模板与继承、规则判定、告警生命周期、升级链 | collector 判定、api 人工操作 | `policy_templates`、`alarm_rule_states`、`alarms`、`alarm_timeline` |
| `notify` | 飞书长连接、卡片、送达记录、静默时段、卡片回调 | collector 收发、api 配置 | `notifications` |
| `audit` | 审计日志 | api 与 collector 均写入 | `audit_logs` |
| `report` | 总览、对比分析的聚合查询与导出 | api | 只读多表 |
| （公共） | 运行参数 | 两者 | `settings`、`collector_status` |

调用链（一次采集周期）：`collect` 落库 → `series` 更新快照 → `alarm` 判定 → `notify` 入队 → `notify` 发送。模块间是进程内直接调用，不引入事件总线。

---

## 7. 数据模型

通用约定：主键 `id`（identity），时间一律 `timestamptz`（UTC 存储，展示按 `Asia/Shanghai`），数值用 `numeric` 保证精度，所有表带 `created_at` / `updated_at`。

### 7.1 账号与权限

| 表 | 关键字段 |
|---|---|
| `users` | `username`（工号，唯一、不区分大小写）、`display_name`、`department`、`job_title`、`phone`、`password_hash`、`role`（admin / engineer / viewer）、`data_scope`（all / own）、`feishu_open_id`、`feishu_user_id`、`status`（active / disabled）、`must_change_password`、`last_login_at`、`last_login_ip` |
| `sessions` | `token_hash`、`user_id`、`expires_at`、`last_seen_at`、`ip`、`user_agent` |
| `login_audit` | `user_id`、`username`、`success`、`reason`、`ip`、`user_agent` |
| `user_follows` | `user_id` + `motor_id` 联合主键 |

### 7.2 台账

| 表 | 关键字段 |
|---|---|
| `zones` | `code`、`name`、`color`、`policy_template_id`（可空） |
| `lines` | `zone_id`、`code`、`name`、`policy_template_id`（可空） |
| `gateways` | `code`、`name`、`host`、`port`、`framer`（rtu / tcp）、`brand`、`model`、`firmware`、`enabled`、`consecutive_failures`、`breaker_opened_at`、`last_ok_at` |
| `motors` | `code`（M-001，唯一）、`name`、`zone_id`、`line_id`、`owner_user_id`、`power_class`（H / M / L）、`rated_kw`、`rated_volt`、`rated_current_a`、`off_current_max_a`（停机电流上限，默认 0.5 A）、`running_current_min_a`（运行电流下限）、`vfd_model`、`install_date`、`last_maint_date`、`location`、`policy_template_id`（选模板，可空）、`policy_override`（jsonb，单机覆盖的阈值字段）、`enabled` |
| `sensors` | `motor_id`、`gateway_id`、`code`（唯一）、`kind`（temperature / current / vibration）、`name`、`slave_id`（1–247）、`register_address`（0–65535）、`register_count`（1–16）、`data_type`（默认 u16）、`byte_order`、`scale`（倍率）、`unit`、`power_type`、`enabled` |

**传感器是最小读取单元**：一次请求读出 `register_count` 个寄存器，再按类型拆到通道（与现有系统一致）。

| `kind` | 寄存器拆分 | 写入样本列 | 现有系统实例 |
|---|---|---|---|
| `temperature` | 1 个：温度 | `temp` | T-01：从站 1，寄存器 0，倍率 0.1，℃ |
| `current` | 依次 A / B / C 相（寄存器数不足 3 个时只有前几相） | `current_a` / `current_b` / `current_c` | C-02：从站 3，寄存器 0 起 3 个，倍率 1.0，A |
| `vibration` | 依次 X / Y / Z | `vib_x` / `vib_y` / `vib_z`，`vib_total` 由三轴算出 | V-01：从站 1，寄存器 1 起 3 个，倍率 0.1，mm/s |

### 7.3 采集

| 表 | 关键字段 |
|---|---|
| `settings` | `key`（collect / notify）、`value`（jsonb）、`version`（乐观锁）、`updated_by` |
| `cycles` | `slot_at`（墙钟槽位，唯一）、`status`（running / completed / late / aborted）、`started_at`、`finished_at`、`duration_ms`、`total_sensors`、`ok_sensors`、`failed_sensors` |
| `gateway_cycle_stats` | `cycle_id` + `gateway_id`、`duration_ms`、`ok_sensors`、`failed_sensors`、`breaker_tripped` |
| `retries` | `cycle_id`、`sensor_id`、`attempt`、`next_attempt_at`、`status`（pending / done / failed）、`last_error` |
| `commands` | `type`（poll_motor / poll_gateway / poll_sensor）、`target_id`、`status`（queued / running / done / failed）、`requested_by`、`result`（jsonb） |
| `sensor_status` | 每传感器一行：`last_read_at`、`last_ok_at`、`last_error_type`、`last_error_msg`、`consecutive_failures`、`ok_24h`、`fail_24h`、`status` |
| `read_failures` | `cycle_id`、`sensor_id`、`error_type`、`error_msg`、`attempt`；只追加，保留 30 天 |
| `collector_status` | 单行：`last_heartbeat_at`、`pid`、`version`、`feishu_ws_connected`、`current_cycle_id` |

### 7.4 时序数据

原始样本采用**宽表**：每台电机每周期一行，趋势查询一次扫描。

```sql
-- 原始样本：按月分区，保留 180 天，过期整月 DROP
create table motor_samples (
  slot_at     timestamptz not null,          -- 周期槽位
  id          bigint generated always as identity,
  motor_id    int not null references motors(id),
  cycle_id    bigint references cycles(id),
  temp        numeric(5,1),                  -- ℃
  current_a   numeric(7,1),                  -- A
  current_b   numeric(7,1),
  current_c   numeric(7,1),
  vib_x       numeric(6,2),                  -- mm/s
  vib_y       numeric(6,2),
  vib_z       numeric(6,2),
  vib_total   numeric(6,2),                  -- 三轴均方根
  quality     smallint not null,             -- 0 完整 / 1 部分缺失
  backfilled  boolean not null default false,
  primary key (slot_at, id),
  unique (motor_id, slot_at)
) partition by range (slot_at);

create index motor_samples_motor_slot_idx on motor_samples (motor_id, slot_at desc);
```

| 表 | 关键字段 | 用途 |
|---|---|---|
| `motor_samples` | 见上 | 24 小时趋势、单机历史 |
| `motor_latest` | 每台一行：各指标最新值、`avg_current`、`load_pct`、`imbalance_pct`、`vib_total`、`operating_state`、`status`、`slot_at`、`quality` | 台账列表、矩阵、总览 KPI、散点图，全部只读这张 100 行的表 |
| `sample_hourly` | `motor_id` + `hour_at`、各指标 avg / min / max、`sample_count`、`ok_count` | 7 天 / 30 天趋势、24 小时 × 产线热力图、同类 P10–P90 带；长期保留 |
| `motor_baselines` | `motor_id` + `operating_state` + `metric`、`mean`、`sample_count`、`computed_at` | "偏离自身基线"规则的基线；每日重算 |

`motor_latest.status` 取值 `ok` / `warn` / `crit` / `off`，判定规则见 8.4；`operating_state` 取值 `off` / `standby` / `running`，见 8.3。

### 7.5 告警与策略

```sql
create table alarms (
  id                bigint generated always as identity primary key,
  code              text not null unique,            -- A-2412
  category          text not null,                   -- link（链路类）/ condition（电机状态类）
  rule_type         text not null,
  motor_id          int references motors(id),       -- 链路类告警可为空
  sensor_id         int references sensors(id),      -- 传感器通信异常时填写
  gateway_id        int references gateways(id),     -- 网关离线时填写
  level             text not null,                   -- crit / warn / info
  status            text not null,                   -- pending / acknowledged / closed
  title             text not null,
  description       text not null,
  advice            text not null,                   -- 处置建议
  value             numeric,
  value_text        text,
  limit_text        text,
  breach_count      int not null default 1,
  first_breached_at timestamptz not null,
  triggered_at      timestamptz not null,
  recovery_at       timestamptz,
  acked_at          timestamptz, acked_by int references users(id),
  closed_at         timestamptz, closed_by int references users(id),  -- 系统自动闭环时为空
  close_reason      text,                            -- manual / auto_recovered
  resolution        text,
  assigned_to       int references users(id),        -- 当前负责人（可转派）
  escalation_level  int not null default 1,
  escalation_due_at timestamptz,
  suppressed_until  timestamptz                      -- 闭环后的重新建单冷却
);

-- 同一对象同一规则同时只允许一条未闭环告警
create unique index alarms_active_motor_uq on alarms (motor_id, rule_type) where status <> 'closed';
create unique index alarms_active_sensor_uq on alarms (sensor_id) where status <> 'closed' and sensor_id is not null;
create unique index alarms_active_gateway_uq on alarms (gateway_id) where status <> 'closed' and gateway_id is not null;
```

| 表 | 关键字段 |
|---|---|
| `alarms` | 见上 |
| `alarm_timeline` | `alarm_id`、`event`（triggered / confirmed / notified / acked / escalated / recovered / rebreached / reassigned / closed）、`actor_user_id`（空表示系统）、`detail`（jsonb） |
| `alarm_rule_states` | `motor_id` + `rule_type`、`consecutive_count`、`first_breached_at`、`last_value`、`active_alarm_id`；重启后判定状态不丢 |
| `policy_templates` | `name`、`is_default`、`temp_limit`、`temp_warn_margin`、`temp_rise_limit`、`current_base_factor`、`overload_deviation_pct`、`imbalance_limit_pct`、`vib_limit`、`vib_warn_ratio`、`confirm_count`、`temp_deviation_pct`、`current_deviation_pct`、`vibration_deviation_pct`、`baseline_days`、`offline_cycles`、`version` |
| `notifications` | `alarm_id`、`channel`、`target_type`（chat / user）、`target_id`、`status`（pending / scheduled / sent / failed）、`retry_count`、`feishu_message_id`、`error`、`triggered_at`、`sent_at`、`read_at` |
| `audit_logs` | `actor_user_id`、`action`、`entity_type`、`entity_id`、`before`、`after`（jsonb）、`affected_count`、`ip`；只追加，不提供修改和删除接口 |

策略继承链：`motors.policy_template_id`（空则取产线 → 区域 → 默认模板）+ `motors.policy_override` 中设置的字段覆盖模板。现有系统是逐台电机配置阈值，迁移时可按电机类型归并为模板，个别电机用覆盖字段保留差异。

---

## 8. 采集服务设计（collector）

### 8.1 一次周期的流程

1. **对齐墙钟**：周期 N 分钟，槽位按 `floor(now / (N × 60 秒))` 计算（15 分钟即 :00 / :15 / :30 / :45）。到点后创建 `cycles` 记录（running）。
2. **并行轮询**：每个启用的网关一个 asyncio 任务，网关内串行（默认并发度 = 网关数 = 5）。每个网关持有一条持久连接，按网关配置的帧格式（rtu / tcp）通信。
3. **逐传感器读取**：每个传感器一次块读（`register_count` ≤ 16），按 `data_type`、`byte_order` 解码后乘 `scale`；单次超时 3 秒。失败分类：`connect_failed`（连不上网关）、`timeout`、`no_response`、`exception`（Modbus 异常码）、`bad_value`。
4. **落库**：批量写 `motor_samples`（该周期至少一个传感器成功的电机才有行，失败的字段留 NULL，图表上表现为断点而不是 0）；更新 `sensor_status`；失败传感器写 `read_failures` 并进入 `retries`；记录 `gateway_cycle_stats`。
5. **更新快照**：批量 upsert `motor_latest`（派生指标见 8.3），状态见 8.4。
6. **收尾**：所有网关任务结束后把周期置为 completed，然后调用规则判定（第 9 节），新告警立即交给通知任务。

**读取耗时**（按现有系统实测）：单个传感器约 1 秒，6 个传感器一轮 5–6 秒。每网关 60 个传感器约 60 秒，5 网关并行，每轮约 1 分钟；预算 9 分钟余量充足，即使周期缩到 5 分钟也只占 20%。

### 8.2 关键机制

| 机制 | 设计 |
|---|---|
| 周期预算 | 预算 = 周期 × 0.6（15 分钟 → 9 分钟）。看门狗每 30 秒检查：超过预算仍未结束的周期立即标记 `late` |
| 补采 | 失败传感器进入 `retries`，退避 1 / 3 / 9 分钟、最多 3 次，超过标记 failed。扫描任务每 15 秒取到期记录执行。补回的值写回**原槽位**的样本行并置 `backfilled = true`；超过 2 个周期的补采任务作废 |
| 熔断 | 每网关计数连续连接失败 / 无响应，达到 5 次打开 60 秒。打开期间不再发起读取，整网关在冷却结束后探测一次，成功则恢复并继续剩余传感器。期间其下电机统一显示离线，只生成一条"网关离线"告警 |
| 单实例与重启恢复 | collector 启动时获取 PostgreSQL 会话级 advisory lock，保证同时只有一个实例；启动时把遗留的 running 周期标记 aborted，未完成的传感器转入补采队列 |
| 召测 | 页面写入 `commands`，collector 每 3 秒扫描执行（电机 → 该电机全部传感器；网关 → 连接测试）。结果写 `commands.result` 并刷新 `motor_latest`，不进入 15 分钟序列 |
| 优雅退出 | 收到 SIGTERM 后不再开始新周期，等待当前周期落库或超时后退出 |

### 8.3 派生指标

| 指标 | 计算 |
|---|---|
| 平均电流 | 三相齐全时取平均；只有 A 相时即 A 相 |
| 负载率 | `平均电流 / 额定电流 × 100` |
| 三相不平衡 | `max(|Ia − 平均|, |Ib − 平均|, |Ic − 平均|) / 平均 × 100`；三相不齐全时不计算 |
| 振动总值 | `√(X² + Y² + Z²)`（与现有系统一致） |
| 运行状态 | 平均电流 < `off_current_max_a` → 停机；≥ `running_current_min_a` → 运行；其余 → 待机（与现有系统一致） |

### 8.4 电机状态

| 状态 | 判定 |
|---|---|
| `off` 离线 | 连续 2 个周期没有任何有效数据，或电机被停用 |
| `crit` 告警 | 存在未闭环的严重告警 |
| `warn` 预警 | 存在未闭环的预警告警，或有规则正在越限确认中（已越限但未达到确认次数） |
| `ok` 正常 | 其他 |

状态由告警驱动，保证矩阵、台账、告警中心三处一致；"确认中"显示为预警，操作员在确认完成前就能看到苗头。

### 8.5 调度任务清单

全部运行在 collector 进程内（APScheduler）：

| 任务 | 触发 | 职责 |
|---|---|---|
| cycle | 每 N 分钟（墙钟对齐） | 主流程，见 8.1 |
| retry_scan | 每 15 秒 | 执行到期的补采 |
| command_scan | 每 3 秒 | 执行召测命令 |
| watchdog | 每 30 秒 | 标记超预算周期；写心跳 |
| notify_dispatch | 事件触发 + 每 30 秒兜底 | 新告警立即发送；重发待发通知；静默时段结束后发摘要 |
| escalation | 每 60 秒 | 未认领告警升级，见 9.5 |
| rollup | 每小时 :05 | 汇总上一小时到 `sample_hourly` |
| baseline | 每日 02:00 | 重算各电机近 30 天分运行状态的基线均值 |
| retention | 每日 02:30 | DROP 180 天前的月分区；清理 30 天前的 `read_failures`、180 天前的 `notifications` |
| partition_ensure | 每周一 | 预建下月分区 |

### 8.6 采集健康指标定义

现有系统的同名指标口径不一致（出现过完整率 110%、丢包率与补采记录对不上），新系统统一定义如下，分母都是"窗口内应读次数 = 启用的传感器数 × 周期数"：

| 指标 | 定义 | 目标 |
|---|---|---|
| 周期完成率 | 未超预算完成的周期数 / 应执行周期数 | ≥ 99% |
| 传感器成功率 | （主周期成功 + 补采成功）/ 应读次数 | ≥ 99.5% |
| 主周期即时成功率 | 主周期成功 / 应读次数 | 展示用 |
| 数据新鲜度 p95 | 各传感器最后一次成功读取距现在的时间，取 95 分位 | ≤ 17 分钟 |
| 补采恢复率 | 补采成功 /（补采成功 + 补采失败） | ≥ 95% |
| 平均周期耗时 | 最近 20 个周期耗时的均值 | ≤ 预算 |

---

## 9. 告警引擎

### 9.1 规则清单

电机状态类（参数来自策略模板，单机可覆盖）：

| 规则 | 判定 | 级别 | 模板参数（默认值） |
|---|---|---|---|
| 温度越限 | 温度 > 上限，连续 N 次 | 严重 | `temp_limit`、`confirm_count`（3） |
| 温度接近上限 | 温度 > 上限 − 预警余量，连续 N 次 | 预警 | `temp_warn_margin`（6 ℃） |
| 过载 | 平均电流 > 额定电流 × 基准系数 × (1 + 偏离%)，连续 N 次 | 严重 | `current_base_factor`（1.0）、`overload_deviation_pct`（10） |
| 三相不平衡 | 不平衡度 > 上限，连续 N 次（超过 1.2 倍升为严重） | 预警 | `imbalance_limit_pct`（10） |
| 振动超标 | 振动总值 > 阈值，连续 N 次 | 严重 | `vib_limit` |
| 振动上升 | 振动总值 > 阈值 × 预警比例，连续 N 次 | 预警 | `vib_warn_ratio`（0.9） |
| 温升速率偏高 | 近 24 小时温度线性回归斜率 > 限值 | 预警 | `temp_rise_limit`（1.0 ℃/天） |
| 偏离自身基线 | 温度 / 平均电流 / 振动总值相对近 30 天同运行状态基线均值的偏离 > 阈值，连续 N 次（只在运行状态判定时生效） | 预警 | `temp_deviation_pct`（8）、`current_deviation_pct`（10）、`vibration_deviation_pct`（30）、`baseline_days`（30） |

链路类（描述采集链路本身，不依赖模板）：

| 规则 | 判定 | 级别 | 去重 |
|---|---|---|---|
| 网关离线 | 连续 2 个周期连不上该网关 | 预警 | 每个网关同时一条；其下传感器不单独建单 |
| 传感器通信异常 | 网关在线，但该传感器连续 3 个周期读取失败（含补采） | 预警 | 每个传感器同时一条 |

阈值默认值需要按真实电机类型设定。原型里的 85 ℃、4.5 mm/s 只是示意；现有两台电机实际配置是温度上限 65 ℃、振动上限 10–15 mm/s、三相不平衡 10%。

每条规则带一段固定的**处置建议**文案（如振动超标 → 检查轴承、联轴器、地脚螺栓与转子平衡），显示在告警详情里，沿用现有系统的文案。

### 9.2 判定流程

每个采集周期收尾后（补采全部完成后对受影响电机再判一次）：

1. 解析该电机的策略（继承链 + 单机覆盖），每轮重新读取，修改下一周期即生效。
2. 电机处于停机状态时，跳过温度、电流、振动类规则；基线偏离只在运行状态下判定。
3. 逐规则计算是否越限：越限则 `consecutive_count + 1`，否则清零。
4. 达到 `confirm_count` 且该规则没有未闭环告警 → 创建告警（pending），写时间线 triggered / confirmed，立即交给通知任务。
5. 已有未闭环告警的规则再次越限 → 只写 rebreached 时间线，不重复建单。
6. 连续 2 次不越限 → 置 `recovery_at`，写 recovered 时间线，并按 9.3 决定是否自动闭环。

### 9.3 告警生命周期

```
链路类：触发 ──（恢复后）──► 系统自动闭环

电机状态类 · 预警：触发 ── 连续 2 个周期恢复正常 ──► 系统自动闭环
                         └─ 已有人认领：保持处理中，等人工闭环

电机状态类 · 严重：触发 ── 认领 ──► 填写处理措施 ──► 人工闭环
                         数值回落只标记"已恢复"，不自动闭环

通用：可转派；超时未认领 / 未闭环 → 升级；闭环后 30 分钟内同一规则不重复建单
```

现有系统一次网关断连会同时生成网关离线加每个传感器一条通信异常（一个根因七条告警）。新系统按 9.1 的去重规则，一个根因只有一条告警；放到 100 台规模，一次网关断连是一条告警而不是 61 条。

### 9.4 与原型的差异

原型策略页的"审批"列与"变更需二次确认"文案去掉，改为：模板变更前调用**影响预览**接口返回受影响台数与电机清单，保存后自动写审计日志（变更前后值、影响台数、操作人）。

### 9.5 升级链与静默时段

- 升级链三级，可配置通知对象与时限：

| 级别 | 通知对象 | 严重告警时限 | 预警告警时限 |
|---|---|---|---|
| 一级 | 电机负责人 | 5 分钟 | 30 分钟 |
| 二级 | 指定账号（如设备科长） | 30 分钟 | 120 分钟 |
| 三级 | 指定账号（如生产副总） | 120 分钟 | 240 分钟 |

- 静默时段可配置（现有系统设为 17:30–08:30）：预警告警不立即发送，入队后在时段结束时合并成一条摘要；严重告警穿透，立即发送。静默时段内的升级同样顺延到时段结束。
- 严重 / 预警 / 提示三级各自有通知开关（沿用现有设置）。现有系统关闭了预警通知，新系统的默认值由你决定。

---

## 10. 飞书通知

| 项 | 设计 |
|---|---|
| 应用类型 | 企业自建应用，开启机器人能力；可沿用现有系统的应用与告警群 |
| 权限范围 | 以应用身份发消息；卡片回调 `card.action.trigger`；通过手机号 / 邮箱查询用户 ID（用于账号绑定） |
| 连接方式 | WebSocket 长连接（lark-oapi），由 collector 进程持有；不需要公网回调地址 |
| 发送对象 | 电机负责人（私聊）+ 值班群。负责人是系统账号并绑定飞书，不再用自由文本 |
| 发送时机 | 告警创建后立即由独立任务发送，不排在采集周期流程里；每条通知记录 `triggered_at` 与 `sent_at` |
| 延迟目标 | 沿用试点验收口径：**告警触发到飞书发出 ≤ 1 分钟**；"通知与响应"面板显示 p50 / p95 |
| 卡片内容 | 标题（级别 + 规则 + 电机名）、电机编号 / 区域 / 产线 / 负责人、实测值 / 阈值、处置建议、连续确认次数、触发时间 |
| 卡片按钮 | 查看详情（打开 `/alarms/{id}`）、认领（回调）、闭环（打开 `/alarms/{id}?close=1`，在页面填写措施） |
| 回调处理 | collector 收到回调 → 校验该飞书用户已绑定系统账号且有认领权限 → 执行认领 → 更新卡片显示"已由某某认领" |
| 账号绑定 | 管理员建号时填写手机号，后端调用飞书接口自动查得 `user_id` / `open_id`；也支持手工填写。用户页提供"发送测试消息"验证 |
| 送达追踪 | 所有发送先写 `notifications` 再发送；接口返回 message_id 记为 sent，失败记 error。兜底任务每 30 秒重发，最多 10 次，超过标记 failed 并在面板显示 |

闭环不在卡片里直接完成，原因是闭环必须填写处理措施，这条规则与页面保持一致。

---

## 11. API 设计

### 11.1 约定

| 项 | 约定 |
|---|---|
| 前缀 | `/api/v1`，REST + JSON |
| 字段命名 | 请求 / 响应 camelCase（Pydantic alias），数据库 snake_case |
| 认证 | Cookie `mp_session`（httpOnly、SameSite=Lax、启用 HTTPS 时加 Secure） |
| 分页 | `page`、`pageSize` → `{ items, total, page, pageSize }`；100 行以内的列表不分页 |
| 排序 / 筛选 | 查询参数，如 `sort=-temp&zone=P1&status=crit` |
| 历史回看 | 总览、序列、分析接口支持 `date=YYYY-MM-DD` 查看历史某一天（沿用现有系统） |
| 错误 | 统一 `{ code, message, details }`；401 未登录、403 无权限、409 版本冲突 |
| 并发控制 | `settings`、`policy_templates` 带 `version`，保存时校验 |
| 文档 | `/api/v1/openapi.json`；交互式文档仅管理员可访问 |

### 11.2 端点清单

| 领域 | 端点（省略前缀） |
|---|---|
| 认证 | `POST /auth/login`、`POST /auth/logout`、`GET /auth/me`、`PUT /auth/password` |
| 用户 | `GET/POST /users`、`PUT /users/{id}`、`PUT /users/{id}/status`、`PUT /users/{id}/password`、`POST /users/{id}/bind-feishu`、`POST /users/{id}/test-notify` |
| 组织与网关 | `zones`、`lines`、`gateways` 的增删改查；`POST /gateways/{id}/poll`（连接测试） |
| 电机 | `GET /motors`（多条件筛选排序）、`GET/PUT /motors/{code}`、`POST /motors/import`、`GET /motors/export`、`POST /motors/{code}/poll`（召测）、`GET /motors/{code}/series`（`range`、`date`）、`GET /motors/{code}/hourly`、`GET /motors/{code}/siblings`、`GET/PUT /motors/{code}/policy`、`POST/DELETE /motors/{code}/follow` |
| 传感器 | `GET/POST /sensors`、`PUT /sensors/{id}`、`POST /sensors/import`、`POST /sensors/{id}/poll` |
| 总览 | `GET /overview`、`/overview/health`、`/overview/priority`、`/overview/trend`、`/overview/rule-dist`、`/overview/loop` |
| 分析 | `GET /analysis/scatter`、`/analysis/status`、`/analysis/heat`、`/analysis/power-compare`、`/analysis/alarm-week` |
| 告警 | `GET /alarms`、`GET /alarms/summary`、`GET /alarms/{id}`（含时间线）、`POST /alarms/{id}/ack`、`POST /alarms/{id}/close`、`POST /alarms/{id}/reassign`、`GET /alarms/closed-recent`、`GET /alarms/export` |
| 策略 | `GET/POST /policies`、`PUT/DELETE /policies/{id}`、`POST /policies/preview`（影响台数） |
| 设置 | `GET/PUT /settings/collect`、`GET/PUT /settings/notify`、`POST /notify/test` |
| 采集健康 | `GET /collection/sli`、`/collection/cycles`、`/collection/gateways`、`/collection/retries`、`/collection/sensor-health`、`/collection/chain` |
| 其他 | `GET /topology`、`GET /audit-logs`、`GET /system/status`、`GET /healthz`、`GET /readyz` |

电机相关的路径参数统一用电机编码（`/motors/M-01/…`），与现有系统一致，链接可直接读。

Excel 导入统一流程：上传 → 解析 → 校验（编码唯一、外键存在、数值合法）→ 预览（新增 / 更新 / 错误行）→ 确认 → 单事务写入并记审计。提供三张模板：电机台账、网关、传感器点位。只接受 `.xlsx`，限制文件大小。

---

## 12. 前端架构

### 12.1 路由与响应式

同一套路由，按视口选择布局：宽度 > 900px 用桌面布局（侧栏 + 顶栏），否则用移动布局（底部 Tab：电机、告警、我的）。

| 路径 | 桌面 | 移动 |
|---|---|---|
| `/login` | 登录 | 登录 |
| `/` | 监测总览 | 提示"请在桌面端查看" |
| `/motors` | 电机台账 | 我的电机（默认"我的"，可切"全部"） |
| `/motors/{code}` | 单机详情 | 单机详情 |
| `/alarms`、`/alarms/{id}` | 告警中心 + 详情抽屉 | 我的告警 + 详情 |
| `/analysis`、`/collection`、`/topology`、`/policy` | 对应页面 | 提示"请在桌面端操作" |
| `/me` | 个人设置 | 我的（账号、权限、关注、通知） |

筛选、排序、时间范围全部放在 URL 查询参数里：链接可分享，飞书卡片的深链在登录后能回到原页面（`?redirect=`）。

### 12.2 主题映射

| 原型变量 | Ant Design Token | 值 |
|---|---|---|
| `--brand` | `colorPrimary` | `#0B7285` |
| `--bg` | `colorBgLayout` | `#F4F6F9` |
| `--surface` | `colorBgContainer` | `#FFFFFF` |
| `--text` / `--text-2` / `--text-3` | `colorText` / `colorTextSecondary` / `colorTextTertiary` | `#0B1220` / `#41506B` / `#667085` |
| `--line` / `--line-3` | `colorBorderSecondary` / `colorBorder` | `#E2E8F0` / `#CBD5E1` |
| `--ok` / `--warn` / `--crit` | `colorSuccess` / `colorWarning` / `colorError` | `#0F7B52` / `#A85A05` / `#B32248` |
| `--off` | 自定义 token `colorOff` | `#5A6B84` |
| `--r` / `--r-sm` | `borderRadiusLG` / `borderRadius` | 12px / 8px |
| 正文字号 | `fontSize` | 13px |
| `--font` | `fontFamily` | PingFang SC / Microsoft YaHei / Noto Sans SC … |

列表密度：舒适 = 默认算法；紧凑 = `compactAlgorithm` + 字号 12.5px。偏好存 localStorage。图表配色（温度 `#C2410C`、电流 `#0E7490`、振动 `#6D28D9`、负载 `#1D4ED8`）作为常量放在 `styles/theme.ts` 供 ECharts 使用。

### 12.3 原型组件到 Ant Design 的对应

| 原型 | 实现 |
|---|---|
| 侧栏导航（分组 + 区域列表 + 用户行） | `Layout.Sider` + `Menu`（`type: 'group'`）；区域列表与用户行为自定义区块 |
| 顶栏搜索（`/` 快捷键） | `Input` + 自定义快捷键提示 |
| 密度切换、指标 / 时间范围切换 | `Segmented` |
| KPI 指标带 | 自定义 `KpiBand` 组件 |
| 带计数的筛选芯片 | `CheckableTag`（自定义计数角标） |
| 台账表格（表头吸附、前两列固定、排序） | `Table` 的 `sticky` + `fixed: 'left'` + `sorter` |
| 告警详情抽屉 | `Drawer`（右侧，520px） |
| 移动端闭环底部弹层 | `Drawer` 的 `placement="bottom"` |
| 轻提示、标签、徽标 | `message`、`Tag`、`Badge` |
| 折线（P10–P90 带 + 阈值线）、散点、环图、热力图 | ECharts |
| 电机矩阵、链路拓扑 SVG、周期甘特 | 自定义组件，原型代码可移植 |
| 移动端底部 TabBar | 自定义（不引入第二套移动组件库） |

### 12.4 现有分析能力与新页面的对应

| 现有系统 | 新系统中的位置 |
|---|---|
| 象限图（温度、电流相对阈值的百分比） | 对比分析的温度 × 负载散点图，可切换为"相对阈值百分比"坐标 |
| 自身趋势（30 天序列 + 基线带） | 单机详情趋势图的灰带与 7 天 / 30 天范围 |
| 同组排名（组内评分与结论文案） | 同产线对比、功率类型对比 |
| 趋势结论（温升斜率 + 结论文案）+ 告警事件标记 | 单机详情趋势图上的告警标记点 |

### 12.5 数据获取策略

| 数据 | staleTime | 轮询间隔（页面可见时） |
|---|---|---|
| 总览、快照、告警列表、采集链路状态 | 30 秒 | 30 秒 |
| 采集健康页 | 15 秒 | 15 秒 |
| 历史序列（24 小时 / 7 天 / 30 天） | 5 分钟 | 不轮询 |
| 配置类（模板、传感器、设置、用户） | 60 秒 | 不轮询，变更后失效 |

接口类型与 hooks 由 orval 从 OpenAPI 生成，前后端不手写同一份类型。

### 12.6 性能

- 路由级懒加载，ECharts 模块按需引入；首屏 JS（不含图表分块）控制在 350 KB gzip 以内。
- 100 行表格不做虚拟滚动。
- 图表用 ResizeObserver 自适应；`prefers-reduced-motion` 时关闭动画。
- 401 统一跳转登录并携带回跳地址；路由级 ErrorBoundary；变更类请求失败统一弹出 `message`。

---

## 13. 账号与权限

### 13.1 角色矩阵

| 能力 | admin（系统管理员） | engineer（工程师） | viewer（只读） |
|---|---|---|---|
| 查看全部电机、总览、分析 | ✓ | ✓ | ✓ |
| 认领 / 闭环 / 转派告警 | ✓ | ✓ | — |
| 召测 | ✓ | ✓ | — |
| 关注、导出 | ✓ | ✓ | 仅关注 |
| 维护台账（区域、产线、电机、网关、传感器、导入） | ✓ | — | — |
| 维护阈值模板、采集设置、通知设置 | ✓ | — | — |
| 账号管理、审计日志 | ✓ | — | — |

数据范围由 `users.data_scope` 决定：`all` 可看全部并可切换"我的"，`own` 只能看自己负责的电机与告警。升级链里的科长、副总用普通账号（engineer 或 viewer）并完成飞书绑定即可接收通知。

### 13.2 登录与会话

- 用户名为工号，管理员建号并设置临时密码，首次登录强制修改。
- argon2id 哈希；会话保存在服务端（随机令牌，库中只存哈希），空闲 12 小时或累计 7 天过期。
- 登录限速：同一账号 + IP 连续失败 5 次锁定 5 分钟；每次登录写 `login_audit`。
- CSRF：`SameSite=Lax` + 要求请求带自定义头（SPA 统一由接口客户端带上）。
- 权限在后端逐接口校验，前端只负责隐藏无权限的入口。

---

## 14. 部署

### 14.1 Docker Compose 服务

| 服务 | 镜像 | 说明 |
|---|---|---|
| `postgres` | `postgres:16-alpine` | 数据卷 `pgdata`；健康检查 `pg_isready`；不对外暴露端口 |
| `migrate` | 应用镜像 | `alembic upgrade head`，发布时执行一次 |
| `api` | 应用镜像 | `uvicorn app.main:app --workers 2`；健康检查 `/healthz` |
| `collector` | 应用镜像（与 api 相同） | `python -m app.collector`；依赖迁移完成 |
| `nginx` | `nginx:alpine` + `frontend/dist` | 唯一对外端口 80 / 443；`/api/` 反向代理到 api；SPA 回退到 `index.html`；gzip |

所有服务 `restart: unless-stopped`；容器以非 root 用户运行；日志输出到标准输出并配置轮转。

### 14.2 镜像与发布

- 一个多阶段 Dockerfile：`node:22` 构建前端 → `python:3.12-slim` + uv 安装后端依赖 → 运行时镜像；另出一个 nginx 镜像打包前端静态资源。
- 发布流程：构建镜像 → 传到服务器（仓库拉取或 `docker save` / `load`）→ `docker compose run --rm migrate` → `docker compose up -d`。
- 配置通过 `.env` 注入：`DATABASE_URL`、`FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`SESSION_SECRET`、`PUBLIC_BASE_URL`（卡片里的链接前缀）、`TZ=Asia/Shanghai`、`LOG_LEVEL`。

### 14.3 服务器规格

单机 2 vCPU / 4 GB 内存 / 50 GB 磁盘即可，留有余量。备份本期不纳入。

---

## 15. 安全

- 密码 argon2id；会话 Cookie httpOnly；启用 HTTPS 时加 Secure。
- 登录限速与审计；禁用账号后会话立即失效。
- SQL 全部经 SQLAlchemy 参数化；上传只接受 `.xlsx` 且限制大小，用 openpyxl 只读模式解析，文件不落盘到 Web 目录。
- nginx 设置 `X-Content-Type-Options`、`X-Frame-Options` 等安全头。
- 飞书应用密钥、会话密钥只存在环境变量，不写日志、不进仓库。
- 审计日志只追加。

---

## 16. 测试与质量

| 层 | 内容 |
|---|---|
| 后端单元测试 | 派生指标（含振动总值、运行状态）、规则判定（表驱动：连续计数、触发、恢复、自动闭环、去重、冷却期）、退避时间、熔断状态机、状态推导、采集健康指标口径 |
| 后端集成测试 | Testcontainers 启动 PostgreSQL，覆盖仓储、迁移、鉴权流程、导入流程 |
| 采集端到端 | 用 pymodbus 服务端写一个 **Modbus 模拟器**（RTU / TCP 两种帧格式，可配置 100 台电机 × 5 网关的数据与故障注入），在硬件到位前验证 100 台规模下每轮耗时约 1 分钟的预期 |
| 飞书 | 客户端打桩，用录制的报文做回放测试 |
| 前端 | Vitest + Testing Library 覆盖筛选、状态展示、闭环表单；msw 模拟接口；Playwright 覆盖登录 → 总览 → 闭环告警（可选） |
| 静态检查 | `tsc --noEmit`、ESLint、Ruff、`mypy --strict`（限定 `app/`） |
| CI | 提交触发 lint + 类型检查 + 测试；打标签构建镜像 |

模拟器建议在第一个采集里程碑就完成，它也是 100 台上线前的回归工具。

---

## 17. 可观测性

- `/healthz` 存活检查、`/readyz` 数据库连通检查。
- `GET /system/status`：collector 最近心跳、当前周期、飞书长连接状态，供顶栏"上轮 09:30 · 1 分 05 秒"与"采集链路"卡片使用。
- 结构化日志带 `request_id`、`user_id`、`cycle_id`、`sensor_id`，`docker logs` 或 journald 查看。
- 建议在另一台机器上用 cron 或 Uptime Kuma 探测 `/healthz`，平台自身宕机时能有人知道。

---

## 18. 实施顺序

| 里程碑 | 内容 | 产出 |
|---|---|---|
| M1 基础 | 仓库骨架、CI、Docker Compose、Alembic、登录 / 会话 / 用户、桌面与移动布局、主题映射 | 可登录的空壳应用 |
| M2 台账与采集 | 区域 / 产线 / 电机 / 网关 / 传感器 + Excel 导入；Modbus 模拟器；collector（轮询、补采、熔断、召测）；采集健康页 | 100 台数据稳定入库 |
| M3 数据与展示 | 样本、快照、小时汇总；总览、台账、单机详情、对比分析 | 页面与原型对齐 |
| M4 告警闭环 | 策略模板与继承、规则引擎（含基线）、告警中心、飞书通知（卡片、回调、升级链）、审计 | 告警从触发到闭环全链路 |
| M5 打磨 | 策略页、拓扑页、导出、关注、移动端完善、100 台模拟验证 | 上线版本 |

现有系统中可以参考后移植的部分：pymodbus 读写与寄存器解码、飞书长连接与卡片、处置建议文案、运行状态判定口径。

---

## 19. 待确认事项

调研后大部分协议细节已明确，剩下这些需要你确认：

1. **C-01 电流传感器的配置**：从站 7、寄存器 12821、只读 1 个寄存器（只有 A 相），与另一台（从站 3、寄存器 0 起 3 个）不同。是设备型号不同，还是配置有误？这决定 100 台的电流传感器怎么配点。
2. **100 台的传感器型号与从站地址规划**：是否与现有同型号（温度 + 三轴振动一体节点、三相电流节点）？从站地址怎么分配？
3. **单网关承载能力**：方案按每网关 20 台电机（60 个传感器）设计，现有网关只带了 6 个传感器，这个容量需要硬件侧确认。
4. **信号强度**：现有网关不返回信号强度和信噪比（接口里都是空）。原型的"信号 dBm"是隐藏，还是需要网关提供寄存器？
5. **飞书应用**：沿用现有的企业自建应用和"设备运维告警群"，还是新建？
6. **预警通知开关**：现有系统关闭了预警通知（只发严重）。新系统默认开还是关？
7. **历史数据**：现有约 50 天的试点数据是否迁入新系统？
8. **阈值模板归并**：现有阈值是逐台配置的，迁到模板时按什么维度归并（按电机类型、按产线）？

---

## 20. 原型需要同步调整的点

| 位置 | 调整 |
|---|---|
| 策略页"策略变更记录" | 去掉"审批"列；副标题改为"变更自动记录操作人与影响台数" |
| 移动端"我的 → 数据说明" | 去掉"离线缓存 最近 20 台" |
| 告警卡片按钮 | 查看详情 / 认领 / 闭环（闭环跳转页面填写措施） |
| 策略页阈值模板列 | 增加基线偏离三项；默认值改为按真实电机类型填写，原型里的 85 ℃、4.5 mm/s 只是示意 |
| 单机详情振动指标 | 显示 X / Y / Z 三轴与总值 |
| 单机详情、台账的"信号 dBm" | 网关不提供时隐藏 |
| 采集健康页 | "点位"改为"传感器"；指标口径按 8.6 |
| 告警详情 | 增加处置建议；链路类告警与状态类告警用不同标签区分 |
| "我的权限" | 由角色矩阵生成，不做硬编码 |

---

## 附录 A. 现有测试系统调研（2026-12-15）

调研方式：只读访问 `http://10.113.2.106:8080` 的页面与 GET 接口，接口定义来自其公开的 `/api/openapi.json`。未触发采集、认领或闭环。

### A.1 技术栈与运行形态

| 项 | 现状 |
|---|---|
| 版本 | v0.7.3，环境标记为 dev |
| 后端 | FastAPI（OpenAPI 3.1），采集线程运行在 API 进程内 |
| 前端 | Vue 3 + vue-router + pinia，Vite 构建，无图表库，nginx 托管 |
| 登录 | 无（`auth_mode: off`） |
| 采集 | pymodbus，Modbus RTU 帧 over TCP；周期 15 分钟；补采最多 3 次、固定间隔 1 分钟 |
| 飞书 | 企业自建应用 + 长连接，告警群"设备运维告警群" |
| 保留 | 原始数据 180 天，基线 30 天 |
| LoRa | 470 MHz，SF7，带宽 125 kHz，码率 4/5，1200 bps |

### A.2 设备与点位

网关：GW-01"一期辅机网关"，`10.112.66.231:10123`，帧格式 rtu，型号登记为"LoRa 网关"。

| 传感器 | 类型 | 所属电机 | 从站 | 寄存器 | 数量 | 倍率 | 单位 |
|---|---|---|---|---|---|---|---|
| T-01 | 温度（外壳温度） | M-01 | 1 | 0 | 1 | 0.1 | ℃ |
| V-01 | 振动速度（三轴） | M-01 | 1 | 1 | 3 | 0.1 | mm/s |
| C-02 | 三相电流 | M-01 | 3 | 0 | 3 | 1.0 | A |
| T-02 | 温度（外壳温度） | M-02 | 2 | 0 | 1 | 0.1 | ℃ |
| V-02 | 振动速度（三轴） | M-02 | 2 | 1 | 3 | 0.1 | mm/s |
| C-01 | 三相电流 | M-02 | 7 | 12821 | 1 | 0.1 | A |

| 电机 | 名称 | 额定 | 温度上限 | 振动上限 | 运行电流下限 |
|---|---|---|---|---|---|
| M-01 | 一期高压机（300 kW） | 500 A | 65 ℃ | 15 mm/s | 300 A |
| M-02 | 一期水泵01（37 kW） | 100 A | 65 ℃ | 10 mm/s | 30 A |

传感器为市电供电的 LoRa 节点；温度与三轴振动在同一节点（同从站），电流是独立节点。

### A.3 现有规则与设置

- 阈值逐台电机配置：温度上限、电流上限、过载百分比、温度 / 电流 / 振动相对基线偏离百分比、三相不平衡、振动上限、温升速率、确认次数（温度 3、电流 3）。
- 运行状态按电流判定：低于 0.5 A 为停机，达到运行电流下限为运行，否则待机。
- 实际出现过的告警类型：LoRa 网关离线、采集传感器通信异常、三相电流不平衡、振动速度越限。
- 通知设置：严重 / 预警 / 提示三级开关（目前只开严重），静默时段 17:30–08:30，负责人为自由文本。
- 分析接口：象限图、自身趋势（含基线带）、同组排名（含结论文案）、趋势结论（含温升斜率与告警事件）。

### A.4 运行数据观察（试点第 51 天）

- 每轮 6 个传感器读取耗时 5–6 秒。
- 补采记录 82 条：75 条恢复、7 条彻底失败；恢复时间中位数 2 分钟、最大约 12 分钟。
- 告警 46 条：链路类 41 条、三相不平衡 4 条、振动越限 1 条；45 条由系统自动闭环，1 条人工闭环；44 条未通知（预警通知关闭）。
- 试点验收项里"异常发现到飞书通知 ≤ 1 分钟"未达标（平均 127.6 秒、最大 247.5 秒）。

这些观察里，网关连接失败和传感器无响应属于现场硬件与网络问题；本方案据此调整的只有系统侧行为，见 A.5。

### A.5 沿用与调整

| 沿用 | 调整 |
|---|---|
| 设备模型：传感器 = 从站 + 寄存器块 + 倍率 | 采集从 API 进程内的线程改为独立进程 |
| Modbus RTU over TCP 与 pymodbus | 阈值从逐台配置改为模板继承 + 单机覆盖 |
| 运行状态按电流阈值判定；振动总值为三轴均方根 | 一次网关断连只生成一条告警，不再每个传感器一条 |
| 飞书长连接、处置建议文案、历史回看 | 通知在告警创建后立即发送，并统计触发到发出的延迟 |
| 试点验收口径（通知 ≤ 1 分钟、完整率 ≥ 95%） | 采集健康指标按 8.6 统一口径 |
| — | 增加登录与角色权限；负责人从自由文本改为系统账号 |
