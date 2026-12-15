@echo off
title ZKTeco SenseFace 2A - Step by step check
cd /d "%~dp0"
echo ============================================================
echo   Checking the SenseFace 2A step by step
echo   (adds and removes one test user: ID 999998)
echo ============================================================
echo.
python main.py --diagnose --device senseface --write-test
echo.
pause
