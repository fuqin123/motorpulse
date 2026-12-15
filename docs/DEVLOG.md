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

<!--
模板：
### M2 · 主题
- [bug] 现象 → 原因 → 修复
- [决策] 选择与理由
-->
