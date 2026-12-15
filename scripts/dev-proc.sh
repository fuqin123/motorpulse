#!/usr/bin/env bash
# 开发环境进程管理：restart {api|collector|simulator|all} / stop / status
set -u
DIR="$(cd "$(dirname "$0")/.." && pwd)/backend"
PY="$DIR/.venv/bin/python"
UVICORN="$DIR/.venv/bin/uvicorn"

start() {
  case "$1" in
    api)       (cd "$DIR" && nohup "$UVICORN" app.main:app --port 8000 > /tmp/mp-api.log 2>&1 &) ;;
    collector) (cd "$DIR" && nohup "$PY" -m app.collector > /tmp/mp-collector.log 2>&1 &) ;;
    simulator) (cd "$DIR" && nohup "$PY" -m app.simulator > /tmp/mp-sim.log 2>&1 &) ;;
  esac
}

case "${1:-status}" in
  start) start "${2:-api}" ;;
  stop)
    pkill -x uvicorn 2>/dev/null
    pkill -f "python -m app.collector" 2>/dev/null
    pkill -f "python -m app.simulator" 2>/dev/null
    echo stopped
    ;;
  restart)
    pkill -x uvicorn 2>/dev/null
    pkill -f "python -m app.collector" 2>/dev/null
    pkill -f "python -m app.simulator" 2>/dev/null
    sleep 1
    start simulator; start api; start collector
    echo restarted
    ;;
  status)
    pgrep -ax uvicorn | head -3
    pgrep -af "app.collector|app.simulator" | grep -v grep | head -3
    ;;
  *)
    echo "usage: $0 {start api|collector|simulator|all|stop|restart|status}"
    ;;
esac
