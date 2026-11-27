@echo off
chcp 65001 >nul
net session >nul 2>&1 || (echo Bu dosyayi YONETICI olarak calistir & pause & exit /b)
schtasks /Delete /TN "Yama" /F
pause
