@echo off
REM =====================================================================
REM  Demo: tamper detection in the change history (ASCII-only wrapper)
REM =====================================================================
setlocal
cd /d "%~dp0"
title AS Zhurnal zamerov - audit demo

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Virtual environment not found. Run start_journal.bat first.
    echo.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" "tools\demo_audit.py"
echo.
pause
