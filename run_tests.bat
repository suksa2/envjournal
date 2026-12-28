@echo off
REM =====================================================================
REM  Tests and integrity check launcher (ASCII only, see tools\tests.py)
REM =====================================================================
setlocal
cd /d "%~dp0"
title AS Zhurnal zamerov - tests

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Virtual environment not found. Run start_journal.bat first.
    echo.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" "tools\tests.py"
pause
