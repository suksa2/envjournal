#!/usr/bin/env bash
# Codespaces: поднимаем сервер в фоне, если он ещё не запущен.
set -euo pipefail
cd "$(dirname "$0")/.."

if python - <<'PY'
import socket
s = socket.socket()
s.settimeout(1)
raise SystemExit(0 if s.connect_ex(("127.0.0.1", 8000)) == 0 else 1)
PY
then
    exit 0
fi

nohup python manage.py runserver 0.0.0.0:8000 > .devserver.log 2>&1 &
