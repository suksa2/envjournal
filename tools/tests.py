"""Запуск автоматических тестов и проверки целостности истории.

Вызывается из run_tests.bat, чтобы русские сообщения выводились из Python,
а не из командного файла.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)

if os.name == "nt":
    os.system("chcp 65001 >nul")
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

PY = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")

print("=" * 66, flush=True)
print("  Автоматические тесты АС «Журнал замеров» (24 проверки)", flush=True)
print("=" * 66, flush=True)
tests = subprocess.run(
    [str(PY), "manage.py", "test", "journal", "-v", "2"], cwd=ROOT, env=ENV
)

print(flush=True)
print("=" * 66, flush=True)
print("  Проверка целостности истории изменений", flush=True)
print("=" * 66, flush=True)
audit = subprocess.run(
    [str(PY), "manage.py", "verify_audit"], cwd=ROOT, env=ENV
)

sys.exit(0 if tests.returncode == 0 and audit.returncode == 0 else 1)
