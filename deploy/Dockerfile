# 多阶段：前端构建 → 后端运行时 → nginx 托管 SPA + /api 反代
# 构建：docker build -t motorpulse:2.0 .
# 运行：docker compose -f deploy/docker-compose.yml up -d

# ---------- 1) 前端构建 ----------
FROM node:22-alpine AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN corepack enable && pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

# ---------- 2) 后端依赖 ----------
FROM python:3.12-slim AS backend-build
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./

# ---------- 3) 运行时（api / collector / migrate 共用） ----------
FROM python:3.12-slim AS runtime
RUN useradd -m -u 1000 mp
WORKDIR /app
COPY --from=backend-build /app/.venv /app/.venv
COPY --from=backend-build /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 TZ=Asia/Shanghai
USER mp
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--workers", "2", "--host", "0.0.0.0", "--port", "8000"]

# ---------- 4) nginx：SPA 静态 + 反代 ----------
FROM nginx:alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /build/dist /usr/share/nginx/html
EXPOSE 80
