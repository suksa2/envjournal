#!/usr/bin/env bash
# Автоматические тесты на Linux и macOS.
set -euo pipefail
cd "$(dirname "$0")"

if [ -x ".venv/bin/python" ]; then
    exec ".venv/bin/python" tools/tests.py
fi
if [ -x ".venv/Scripts/python.exe" ]; then
    exec ".venv/Scripts/python.exe" tools/tests.py
fi

echo "Сначала запустите ./start_journal.sh — он создаст виртуальное окружение."
exit 1
