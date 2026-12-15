# MotorPulse 2.0 部署文档

> 适用版本 v2.0 · Ubuntu 24.04 / Windows
> 部署物：`deploy/Dockerfile`（多阶段）、`deploy/docker-compose.yml`（生产）、`deploy/docker-compose.dev.yml`（开发用 PG）、`deploy/nginx.conf`、`.env.example`

---

## 0. 组件与端口总览

| 组件 | 说明 | 端口 |
|---|---|---|
| nginx | 唯一对外入口：SPA 静态资源 + `/api` 反代 | **80**（对外） |
| api | FastAPI，2 worker | 8000（仅容器网络内） |
| collector | 采集进程：轮询网关、规则判定、通知 | 不监听端口 |
| simulator | Modbus 模拟器（硬件未到位时用；生产可移除） | 10500–10504（容器网络内） |
| postgres | PostgreSQL 16 | 5432（仅容器网络内，**不对外**） |

- 数据库连接：容器内主机名 `postgres`；开发/原生部署为 `localhost:15432`（dev compose 映射）。
- 默认账号（seed 写入，首次登录后请改密）：`admin / Admin@123`（管理员）、`zhang / Zhang@123`、`guest / Guest@123`（只读）。
- 飞书未配置凭据时为 **mock 模式**：通知落库并记录卡片内容，不真发（顶栏显示"飞书 mock"）。

---

## 1. Ubuntu 24.04 · Docker 部署（推荐）

### 1.1 前置条件

```bash
# Docker + compose 插件（Ubuntu 24.04 仓库版即可）
sudo apt update
sudo apt install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo usermod -aG docker $USER   # 重新登录生效
docker --version && docker compose version
```

单机规格：2 vCPU / 4 GB 内存 / 50 GB 磁盘即可（数据量约 300–500 MB/年）。

### 1.2 获取代码

```bash
# 厂内网：从发布机拷贝（不依赖外网 git）
scp -r motorpulse/ user@server:/opt/motorpulse
# 或有外网时
git clone <你的仓库地址> /opt/motorpulse
cd /opt/motorpulse
```

> 厂内部署常见做法：在有外网的机器 `docker save` 出镜像，`docker load` 进服务器。
> 见 1.6 离线部署。

### 1.3 配置环境变量

```bash
cd /opt/motorpulse
cp .env.example .env
nano .env     # 至少修改：POSTGRES_PASSWORD、SESSION_SECRET
```

`.env` 关键项：

| 变量 | 说明 |
|---|---|
| `POSTGRES_PASSWORD` | **必改**，数据库密码 |
| `SESSION_SECRET` | **必改**，生成：`python3 -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `FEISHU_APP_ID` / `FEISHU_APP_SECRET` | 企业自建应用凭据；留空 = mock 模式 |
| `PUBLIC_BASE_URL` | 飞书卡片里"查看详情"的链接前缀，如 `http://10.1.6.100` |
| `TZ` | 固定 `Asia/Shanghai` |

> 数据库地址**不要改**：compose 已把 `DATABASE_URL` 指向容器网络内的 `postgres` 服务。

### 1.4 构建与启动

在**仓库根目录**执行。两个注意点：

- **必须带 `--env-file .env`**：compose 的变量插值默认从 `deploy/`（compose 文件所在目录）读 `.env`，
  不加这个参数，`.env` 里的 `WEB_PORT`、`POSTGRES_PASSWORD` 等不会生效（容器内的环境变量 env_file 不受影响）。
- **对外端口**：nginx 默认绑 80；被占用时在 `.env` 里改 `WEB_PORT=8180` 等后重新 `up -d nginx`。

```bash
# 1) 构建镜像（首次约 3–5 分钟；前端在容器内 pnpm build）
docker compose --env-file .env -f deploy/docker-compose.yml build

# 2) 启动数据库与入口
docker compose --env-file .env -f deploy/docker-compose.yml up -d postgres nginx

# 3) 执行数据库迁移（一次性容器）
docker compose --env-file .env -f deploy/docker-compose.yml run --rm migrate

# 4) 写入演示种子（幂等；含 100 电机/300 传感器/演示告警/24h 历史。真实台账用 Excel 导入替代）
docker compose --env-file .env -f deploy/docker-compose.yml run --rm migrate python -m scripts.seed

# 5) 启动应用进程
docker compose --env-file .env -f deploy/docker-compose.yml up -d
docker compose --env-file .env -f deploy/docker-compose.yml ps     # 全部 Up/Exited(0) 即正常
```

### 1.5 网关地址：模拟器模式 vs 真实硬件

seed 写入的网关地址是 `127.0.0.1:10500–10504`，**只在"宿主机直跑 collector"时有效**。
容器部署时 collector 在容器网络里，需要改成：

**A. 使用内置模拟器（无硬件演示）** —— 把网关主机名改为服务名 `simulator`：

```bash
docker compose --env-file .env -f deploy/docker-compose.yml exec postgres \
  psql -U motorpulse -c "update gateways set host='simulator';"
```

改完等下一个采集周期（15 分钟内的整点槽位），或重启 collector 立即生效：

```bash
docker compose --env-file .env -f deploy/docker-compose.yml restart collector
```

**B. 接真实网关（生产）** —— 在页面"设备与链路"/台账里把 5 台网关的地址改为真实 IP 与端口
（或用 Excel 导入覆盖）。此时可移除模拟器服务：编辑 `deploy/docker-compose.yml` 删掉 `simulator`
服务段后 `docker compose --env-file .env -f deploy/docker-compose.yml up -d --remove-orphans`。

### 1.6 验证清单

```bash
curl -s http://localhost/healthz          # {"ok":true}
curl -s http://localhost/readyz           # {"ok":true,"db":true}
```

浏览器打开 `http://<服务器IP>` → 登录页 → `admin / Admin@123`：

- 监测总览有 KPI 与告警；
- 顶栏显示 `collector 在线 · 上轮 hh:mm`（seed 心跳为旧值，等第一个真实周期后刷新）；
- 采集健康页：周期完成率、传感器成功率、补采队列；
- 用台账页"召测"按钮做一次单机召测（应数秒内返回真实 Modbus 数据）。

### 1.7 日常运维

```bash
# 日志（JSON 结构化）
docker compose --env-file .env -f deploy/docker-compose.yml logs -f api
docker compose --env-file .env -f deploy/docker-compose.yml logs -f collector

# 重启 / 升级
docker compose --env-file .env -f deploy/docker-compose.yml restart api collector
docker compose --env-file .env -f deploy/docker-compose.yml build && \
docker compose --env-file .env -f deploy/docker-compose.yml run --rm migrate && \
docker compose --env-file .env -f deploy/docker-compose.yml up -d

# 数据库备份（本期架构未含备份，如需可手动）
docker compose --env-file .env -f deploy/docker-compose.yml exec postgres \
  pg_dump -U motorpulse motorpulse > backup_$(date +%F).sql
```

> collector 有 PostgreSQL advisory lock 单实例保护：重复启动的实例会自动退出，属正常。

### 1.8 离线部署（无外网服务器）

```bash
# 有外网的构建机（仓库根目录）
docker compose --env-file .env -f deploy/docker-compose.yml build
docker save \
  motorpulse-migrate:2.0 motorpulse-api:2.0 motorpulse-collector:2.0 \
  motorpulse-simulator:2.0 motorpulse-web:2.0 -o mp-images.tar
scp mp-images.tar user@server:/tmp/

# 服务器
docker load -i /tmp/mp-images.tar
# 然后按 1.3–1.6 执行；build 步骤跳过（compose 直接使用已 load 的同名镜像）
```

---

## 2. Windows 部署

两种方式：**A. Docker Desktop（与生产同款，推荐）**；**B. 原生进程（开发/轻量演示）**。

### 2.0 Windows 通用前提：下载与缓存不进 C 盘

按你的要求，所有会"下载/缓存"的东西都放非系统盘（下文以 `D:\dev` 为例）。
**项目代码本身也建议放 D 盘**（node_modules、镜像层都很大）：

```powershell
mkdir D:\dev\motorpulse   # 把仓库放在这里
```

#### Docker Desktop 的 C 盘问题（方式 A 必读）

Docker Desktop（WSL2 后端）的镜像与卷默认存在 C 盘的 WSL 虚拟磁盘里，构建一次本项目约增长 2–3 GB。
迁移方法（Windows 11 / 新版 Docker Desktop）：

1. Docker Desktop → Settings → Resources → **Advanced** → Disk image location 改到 `D:\dev\docker-data`；
2. 旧版无此选项：导出再导入 WSL 发行版：
   ```powershell
   wsl --shutdown
   wsl --export docker-desktop-data D:\dev\wsl\docker-desktop-data.tar
   wsl --unregister docker-desktop-data
   wsl --import docker-desktop-data D:\dev\wsl\docker-desktop-data D:\dev\wsl\docker-desktop-data.tar
   ```
3. 仓库目录若在 WSL 内编译（方式 A 不需要进 WSL，直接 PowerShell 跑 compose 即可）。

### 2.1 方式 A：Docker Desktop（推荐，与 Ubuntu 完全同款）

1. 安装 Docker Desktop for Windows，Settings → General 勾选 **Use WSL 2 based engine**；
2. 按 2.0 把磁盘位置迁到 D 盘；
3. 其余步骤与 Ubuntu **完全一致**（PowerShell 里执行，`/` 换成 `\` 亦可）：

```powershell
cd D:\dev\motorpulse
copy .env.example .env
notepad .env                # 改 POSTGRES_PASSWORD / SESSION_SECRET

docker compose --env-file .env -f deploy\docker-compose.yml build
docker compose --env-file .env -f deploy\docker-compose.yml up -d postgres nginx
docker compose --env-file .env -f deploy\docker-compose.yml run --rm migrate
docker compose --env-file .env -f deploy\docker-compose.yml run --rm migrate python -m scripts.seed
docker compose --env-file .env -f deploy\docker-compose.yml up -d

curl http://localhost/healthz
# 模拟器模式修正网关地址（同 1.5）
docker compose --env-file .env -f deploy\docker-compose.yml exec postgres psql -U motorpulse -c "update gateways set host='simulator';"
docker compose --env-file .env -f deploy\docker-compose.yml restart collector
```

浏览器访问 `http://localhost`。防火墙如需局域网访问：放行 80 端口入站。

### 2.2 方式 B：原生 Windows（不用 Docker 跑应用，适合开发机/演示）

组件：Python 3.12（uv 管依赖）+ Node 22+（pnpm）+ PostgreSQL 16（原生 zip 版）。

#### 步骤 1：工具链与缓存全部指向 D 盘

```powershell
# —— uv（Python 包管理）——
# 安装前先设安装位置与缓存（默认会装到 C:\Users\...\，必须覆盖）
$env:UV_INSTALL_DIR = "D:\dev\tools\uv"
$env:UV_CACHE_DIR   = "D:\dev\cache\uv"
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
# 持久化缓存变量（新开终端也生效）
setx UV_CACHE_DIR D:\dev\cache\uv

# —— Node 22 LTS + pnpm ——
# Node 安装包自定义路径到 D:\dev\tools\node
pnpm config set store-dir D:\dev\store\pnpm
npm  config set cache    D:\dev\cache\npm
```

#### 步骤 2：PostgreSQL 16（zip 免安装版，数据在 D 盘）

```powershell
# 从 https://www.enterprisedb.com/download-postgresql-binaries 下载 windows x64 zip
Expand-Archive postgresql-16.*-windows-x64.zip -DestinationPath D:\dev\tools\
D:\dev\tools\pgsql\bin\initdb -D D:\dev\pgdata -U motorpulse --pwfile=nonce -E UTF8
D:\dev\tools\pgsql\bin\pg_ctl -D D:\dev\pgdata -o "-p 15432" -l D:\dev\pgdata\log.txt start
D:\dev\tools\pgsql\bin\createdb -U motorpulse -p 15432 motorpulse
```

> 也可以只把数据库跑在 Docker 里（`docker compose -f deploy\docker-compose.dev.yml up -d`），
> 应用进程在 Windows 原生跑——混合模式，省去 PG 安装。

#### 步骤 3：后端（三个进程）

```powershell
cd D:\dev\motorpulse\backend
uv sync                                    # 创建 .venv 并装依赖（缓存已在 D 盘）
copy ..\.env.example .env
# .env 里 DATABASE_URL 改为：postgresql+asyncpg://motorpulse:<密码>@localhost:15432/motorpulse

uv run alembic upgrade head
uv run python -m scripts.seed              # 演示数据；真实台账用 Excel 导入

# 三个终端分别执行（或用 nssmi/计划任务做服务化）：
uv run python -m app.simulator             # 模拟器（监听 127.0.0.1:10500-10504）
uv run uvicorn app.main:app --workers 2 --port 8000
uv run python -m app.collector
```

> 原生模式下 seed 的网关地址 `127.0.0.1` 与模拟器一致，**无需修正**。
> 接真实网关时在台账里把地址改为真实 IP。

#### 步骤 4：前端

```powershell
cd D:\dev\motorpulse\frontend
pnpm install
pnpm build            # 类型检查 + 产出到 dist/
pnpm preview --host 0.0.0.0 --port 4173
# preview 会继承 vite.config.ts 里 server.proxy：/api → http://localhost:8000
```

浏览器访问 `http://<本机IP>:4173`。开发调试则用 `pnpm dev`（5173 端口，同样带 /api 代理）。

> 原生 Windows 若要"更像生产"的入口（80 端口 + 静态 + 反代），可在 Windows 上装
> nginx/Windows 或 Caddy 反代 `:8000` 与 `dist/`；演示场景用 `pnpm preview` 已足够。

---

## 3. 速查表

| 项 | 值 |
|---|---|
| 入口地址 | Docker：`http://<主机>`（80）；Windows 原生：`http://<主机>:4173` |
| 数据库 | 容器内 `postgres:5432`；宿主机 `localhost:15432`（dev compose / 原生 PG） |
| 模拟器端口 | GW-01..05 → `127.0.0.1:10500..10504`（RTU over TCP） |
| 登录账号 | admin/Admin@123 · zhang/Zhang@123 · guest/Guest@123 |
| 配置文件 | `.env`（应用）；阈值/周期/通知在页面"策略与阈值""采集设置"（settings 表） |
| 日志 | `docker compose logs -f api collector`（JSON 结构化） |

## 4. 常见问题（FAQ）

| 现象 | 原因 / 处理 |
|---|---|
| migrate `exit 255`：`exec /app/.venv/bin/alembic: no such file or directory` | 构建上下文把**宿主机的 `backend/.venv`** 打进了镜像，覆盖了容器内 uv 装的 venv（shebang 指向宿主绝对路径）。仓库根已带 `.dockerignore`（排除 `.venv`/`node_modules`），若自己改了 Dockerfile 注意保留 |
| `password authentication failed for user "motorpulse"` | 修改 `.env` 的 `POSTGRES_PASSWORD` 后 postgres 数据卷仍是旧密码初始化的（该变量只影响首次 initdb）。处理：`docker compose --env-file .env -f deploy/docker-compose.yml down -v` 清卷重来（数据会丢，重新迁移+seed） |
| nginx 起不来 `bind host port 0.0.0.0:80 address already in use` | 80 被占：`.env` 改 `WEB_PORT=8180` 后 `docker compose --env-file .env -f deploy/docker-compose.yml up -d nginx` |
| `collector 离线`（顶栏） | collector 容器没起或心跳超 90 秒：`docker compose logs collector`；注意 collector 有单实例 advisory lock |
| 采集健康页成功率 0 / 传感器全部超时 | 容器部署后忘了改网关地址（见 1.5）；或模拟器没启动 |
| 周期一直 `late` | 周期预算 = 周期 × 0.6；网关串行读取慢时在"采集设置"里调大周期或减小预算比例 |
| 飞书通知没发出 | 未配置凭据 = mock 模式（正常）；配置后检查 `FEISHU_APP_ID/SECRET` 与 `PUBLIC_BASE_URL` |
| 15432 端口被占用 | dev compose 端口冲突：改 `deploy/docker-compose.dev.yml` 里的宿主端口，并同步改 `.env` 的 `DATABASE_URL` |
| Windows 上 `pnpm install` 卡住 | 确认 store-dir 已指向 D 盘；国内网络可再设 `pnpm config set registry https://registry.npmmirror.com` |
| 数据丢了想重来 | `docker compose run --rm migrate python -m scripts.seed --force`（清空并重建演示数据） |
| 时间显示差 8 小时 | 确认 `.env` 里 `TZ=Asia/Shanghai`；库内一律存 UTC，页面按此时区展示 |
