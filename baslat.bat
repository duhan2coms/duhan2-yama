@echo off
chcp 65001 >nul
net session >nul 2>&1 || (echo Yonetici izni isteniyor... & powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
cd /d "%~dp0"
where python >nul 2>nul || (echo Python kurulu degil. python.org adresinden kur, kurarken "Add Python to PATH" kutusunu isaretle. & pause & exit /b)
python -m pip install -q -r requirements.txt
python yama.py %*
pause
