@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul || (echo Python kurulu degil. python.org adresinden kur, kurarken "Add Python to PATH" kutusunu isaretle. & pause & exit /b)
python -m pip install -q -r requirements.txt
python yama.py %*
pause
