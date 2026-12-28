"""Запуск учебного стенда АС «Журнал замеров».

Скрипт вызывается из start_journal.bat и выполняет подготовку окружения:
создаёт виртуальное окружение при первом запуске, устанавливает зависимости,
применяет миграции, наполняет базу демонстрационными данными и запускает
сервер разработки, открывая браузер.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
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

ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
VENV = ROOT / ".venv"
VENV_PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def say(text=""):
    print(text, flush=True)


def run(command, **kwargs):
    return subprocess.run(command, cwd=ROOT, **kwargs)


def venv_works() -> bool:
    """Проверяет, что окружение запускается и содержит Django."""
    if not VENV_PY.exists():
        return False
    try:
        check = subprocess.run([str(VENV_PY), "-c", "import django"], cwd=ROOT,
                               capture_output=True, timeout=120)
        return check.returncode == 0
    except Exception:
        return False


def ensure_environment():
    if venv_works():
        return True
    if VENV.exists():
        say("Окружение повреждено — создаём заново...")
        shutil.rmtree(VENV, ignore_errors=True)

    say("[1/4] Создание виртуального окружения...")
    result = run([sys.executable, "-m", "venv", str(VENV)])
    if result.returncode != 0 or not VENV_PY.exists():
        say("Не удалось создать виртуальное окружение Python.")
        return False

    say("[2/4] Установка зависимостей: Django 5.2, matplotlib, openpyxl...")
    result = run([str(VENV_PY), "-m", "pip", "install", "--disable-pip-version-check",
                  "-q", "-r", "requirements.txt"])
    if result.returncode != 0:
        say("Не удалось установить зависимости. Проверьте подключение к сети.")
        return False
    return True


def free_port(start=8000, stop=8010):
    for port in range(start, stop + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if probe.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


def main():
    say("=" * 66)
    say("  АС «Журнал замеров» — электронный журнал температуры и давления")
    say("  ФГУП «ЦентрУправлениеПроект» · шифр темы ЖЗ-2026 · учебный стенд")
    say("=" * 66)
    say()

    if not ensure_environment():
        return 1

    say("[3/4] Подготовка базы данных...")

    result = run([str(VENV_PY), "manage.py", "migrate", "--noinput"])
    if result.returncode != 0:
        say("Миграции не выполнены. Смотрите сообщение выше.")
        return 1

    result = run([str(VENV_PY), "manage.py", "seed_demo", "--if-empty"])
    if result.returncode != 0:
        say("Не удалось подготовить демонстрационные данные.")
        return 1

    port = free_port()
    url = f"http://127.0.0.1:{port}/login/"
    say(f"[4/4] Запуск сервера: {url}")
    say("      Учётные записи: admin / admin12345, operator / operator12345")
    say("      Остановка сервера — Ctrl+C или закрытие этого окна.")
    say()

    threading.Timer(2.5, lambda: webbrowser.open(url)).start()
    process = subprocess.Popen(
        [str(VENV_PY), "manage.py", "runserver", f"127.0.0.1:{port}"], cwd=ROOT
    )
    try:
        process.wait()
    except KeyboardInterrupt:
        process.terminate()
        process.wait(timeout=10)
    say()
    say("Сервер остановлен.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
