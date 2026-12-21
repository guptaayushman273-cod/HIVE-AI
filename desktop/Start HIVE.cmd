@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1"
if errorlevel 1 (
 echo HIVE failed to start. Please keep this error visible for troubleshooting.
 pause
 exit /b 1
)
