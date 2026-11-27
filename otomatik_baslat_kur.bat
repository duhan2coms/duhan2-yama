@echo off
chcp 65001 >nul
net session >nul 2>&1 || (echo Bu dosyayi YONETICI olarak calistir: sag tik ^> Yonetici olarak calistir & pause & exit /b)
schtasks /Create /TN "Yama" /TR "\"%~dp0calistir.bat\"" /SC ONLOGON /RL HIGHEST /F
if %errorlevel%==0 (echo Tamam: Yama artik Windows acilinca yonetici yetkisiyle kendiliginden baslar.) else (echo Kurulamadi.)
pause
