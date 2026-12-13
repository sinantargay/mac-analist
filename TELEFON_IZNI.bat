@echo off
chcp 65001 >nul
REM Telefon bağlanamazsa: bu dosyaya SAĞ TIKLAYIP "Yönetici olarak çalıştır" deyin.
REM Windows Güvenlik Duvarı'nda yalnızca ev (özel) ağı için 8765 portunu açar.
netsh advfirewall firewall delete rule name="Mac Analist" >nul 2>&1
netsh advfirewall firewall add rule name="Mac Analist" dir=in action=allow protocol=TCP localport=8765 profile=private
if errorlevel 1 (
  echo.
  echo HATA: Bu dosyayi sag tiklayip "Yonetici olarak calistir" ile acin.
) else (
  echo.
  echo Tamam! Telefonunuz artik baglanabilir.
  echo Not: Wi-Fi aginiz Windows'ta "Ozel" olarak ayarli olmali.
)
pause
