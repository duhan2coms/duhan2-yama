@echo off
chcp 65001 >nul
cd /d "%~dp0"
python yama.py --selftest
pause
