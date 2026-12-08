@echo off
setlocal
chcp 65001 >nul
title Autopost TikTok - ShardX
cd /d "%~dp0"

if exist "%USERPROFILE%\miniconda3\python.exe" (
    "%USERPROFILE%\miniconda3\python.exe" app.py
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" app.py
) else (
    where python >nul 2>nul
    if not errorlevel 1 (
        python app.py
    ) else (
        py -3 app.py
    )
)

if errorlevel 1 (
    echo.
    echo [LOI] Khong khoi dong duoc ung dung. Kiem tra thong bao phia tren.
    pause
)
