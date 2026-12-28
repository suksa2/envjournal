@echo off
REM =====================================================================
REM  Recreate the demo data set (places, norms, measurements, history)
REM  ASCII-only wrapper: Russian messages are printed by Django in UTF-8.
REM =====================================================================
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
cd /d "%~dp0"
title AS Zhurnal zamerov - reset demo data

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Virtual environment not found. Run start_journal.bat first.
    echo.
    pause
    exit /b 1
)

echo All measurements, change history and check results will be deleted
echo and created again. Continue? [Y/N]
choice /c YN /n >nul
if errorlevel 2 goto end

echo.
".venv\Scripts\python.exe" manage.py seed_demo --reset

:end
echo.
pause