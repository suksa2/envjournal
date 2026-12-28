#!/usr/bin/env bash
# Запуск АС «Журнал замеров» на Linux и macOS.
set -euo pipefail
cd "$(dirname "$0")"

if command -v python3 >/dev/null 2>&1; then
    PY=python3
elif command -v python >/dev/null 2>&1; then
    PY=python
else
    echo "Python 3.10+ не найден. Установите Python с https://www.python.org/downloads/"
    echo "На macOS также можно выполнить: brew install python"
    exit 1
fi

"$PY" - <<'PY'
import sys
if sys.version_info < (3, 10):
    raise SystemExit("Нужен Python 3.10 или новее.")
PY

exec "$PY" tools/launcher.py
