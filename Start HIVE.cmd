@echo off
cd /d "%~dp0"
if not exist "desktop\scripts\start.ps1" (
 echo Extract the entire GitHub ZIP before opening Start HIVE.cmd.
 pause
 exit /b 1
)
call "desktop\Start HIVE.cmd"
