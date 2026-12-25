#!/usr/bin/env bash
# Supervised, detached operator service. Usage: scripts/service.sh start|stop|status
set -euo pipefail
cd "$(dirname "$0")/.."; mkdir -p var
P=var/supervisor.pid
alive() { [ -f $P ] && kill -0 "$(cat $P)" 2>/dev/null; }
case "${1:-status}" in
  start) alive && { echo "already running"; exit 0; }
    PYTHONPATH=src PYTHONUNBUFFERED=1 setsid nohup bash -c 'trap "kill \$c; exit" TERM; while :; do .venv/bin/python -m operator_agent.service --transport relay & c=$!; wait $c; echo "restarting"; sleep 2; done' >> var/service.log 2>&1 &
    echo $! > $P; echo started ;;
  stop) if alive; then G=$(cat $P); kill -TERM -- "-$G" || true; for _ in $(seq 60); do pgrep -g "$G" >/dev/null || break; sleep 0.5; done; fi; if [ -n "${G:-}" ] && pgrep -g "$G" >/dev/null; then echo "graceful stop timed out, killing group $G"; kill -KILL -- "-$G"; fi; rm -f $P; echo stopped ;;
  status) alive && echo "running (supervisor $(cat $P))" || echo "not running" ;;
esac
