@echo off
cd /d "%~dp0"
title Tim Tro - Web
set PY=
python -c "import sys" >nul 2>nul
if not errorlevel 1 set PY=python
if not defined PY (
  py -3 -c "import sys" >nul 2>nul
  if not errorlevel 1 set PY=py -3
)
if not defined PY goto nopython
%PY% -c "import fastapi, uvicorn, playwright, httpx, bs4, cryptography, reportlab, PIL" >nul 2>nul
if errorlevel 1 goto install
:run
echo Dang mo web Tim Tro tai http://127.0.0.1:8000 (dong cua so nay de tat)
start "" http://127.0.0.1:8000
%PY% -m uvicorn server.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto fail
exit /b 0
:install
echo Lan dau chay: dang cai thu vien, cho vai phut...
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto fail
%PY% -m playwright install chromium
if errorlevel 1 goto fail
goto run
:nopython
echo Khong tim thay Python. Cai tu https://www.python.org/downloads/ va tick "Add Python to PATH".
start https://www.python.org/downloads/
pause
exit /b 1
:fail
echo.
echo ==== CO LOI - hay chup man hinh nay ====
pause
exit /b 1
