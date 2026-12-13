@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Mac Analist
echo Eski Mac Analist kopyalari kapatiliyor...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -like '*arayuz.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
timeout /t 1 /nobreak >nul
set MAC_ANALIST_BAT=1
set MAC_ANALIST_YENIDEN=
:basla
python arayuz.py
if %errorlevel%==3 (
  set MAC_ANALIST_YENIDEN=1
  goto basla
)
if errorlevel 1 pause
