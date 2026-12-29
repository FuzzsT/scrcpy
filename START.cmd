@echo off
cd /d "%~dp0"
if exist Scrcpy-AIO.exe (start "" Scrcpy-AIO.exe & exit /b 0)
py -3.12 aio.py
if errorlevel 1 pause
