@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo TANI MODU: telefondan oyuna tikla, bu penceredeki satirlari bana yaz.
python yama.py --debug
pause
