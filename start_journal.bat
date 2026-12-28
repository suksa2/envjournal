@echo off
REM =====================================================================
REM  AS "Zhurnal zamerov" / EnvJournal - study stand launcher
REM  All Russian messages are printed by tools\launcher.py, so this file
REM  stays ASCII-only and works with any console code page.
REM =====================================================================
setlocal
cd /d "%~dp0"
title AS Zhurnal zamerov - study stand

REM --- 1. Готовое окружение, если оно рабочее на этом компьютере ---
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import django" >nul 2>nul
    if not errorlevel 1 (
        set "PYEXE=.venv\Scripts\python.exe"
        goto run
    )
    echo Existing .venv cannot be used on this computer - recreating it...
    rmdir /s /q ".venv" >nul 2>nul
)

REM --- 2. Поиск установленного Python ---
set "PYEXE="
where py >nul 2>nul
if not errorlevel 1 (
    py -3.12 -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PYEXE=py -3.12"
)

if not defined PYEXE (
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3 -c "import sys" >nul 2>nul
        if not errorlevel 1 set "PYEXE=py -3"
    )
)

if not defined PYEXE (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import sys" >nul 2>nul
        if not errorlevel 1 set "PYEXE=python"
    )
)

if not defined PYEXE (
    echo.
    echo Python 3.12 was not found.
    echo Install it from https://www.python.org/downloads/
    echo During setup enable "Add python.exe to PATH", then run this file again.
    echo.
    pause
    exit /b 1
)

:run
%PYEXE% "tools\launcher.py"
if errorlevel 1 (
    echo.
    echo The stand stopped with an error. See the messages above.
    pause
)
