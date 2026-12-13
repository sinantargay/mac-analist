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
set KOD=%errorlevel%
set MAC_ANALIST_YENIDEN=1
if %KOD%==3 goto basla
echo.
echo Program beklenmedik sekilde kapandi (kod %KOD%). 10 saniye sonra yeniden aciliyor...
echo Tamamen kapatmak istiyorsaniz bu pencereyi kapatin.
timeout /t 10 /nobreak >nul
goto basla
