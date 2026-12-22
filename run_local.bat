@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
python -m pip install -q numpy requests pdfplumber tzdata
if errorlevel 1 goto fail
python scripts\nfl.py
python scripts\update.py
if errorlevel 1 pause
start "" "site\index.html"
exit /b
:fail
echo.
echo Update failed. See the message above.
pause
