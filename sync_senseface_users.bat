@echo off
title ZKTeco SenseFace 2A - Sync Users to Machine Memory
cd /d "%~dp0"
echo ============================================================
echo   Syncing Mapped ERP Users (Employees & Students) to SenseFace 2A
echo ============================================================
echo.
python main.py --sync-users --device senseface
echo.
pause
