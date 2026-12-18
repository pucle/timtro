@echo off
cd /d "%~dp0"
title Tim nha tro - Facebook
echo === Tim nha tro - Facebook ===
echo Thu muc: %cd%
echo.

set PY=
python -c "import sys" >nul 2>nul
if not errorlevel 1 set PY=python
if not defined PY (
  py -3 -c "import sys" >nul 2>nul
  if not errorlevel 1 set PY=py -3
)
if not defined PY goto nopython
echo Dung Python: %PY%
%PY% --version

%PY% -c "import playwright" >nul 2>nul
if errorlevel 1 goto installpw
:pwok
%PY% -c "import reportlab, PIL" >nul 2>nul
if errorlevel 1 goto installpdf
:pdfok

echo Dang mo ung dung...
%PY% app.py
if errorlevel 1 goto fail
exit /b 0

:installpw
echo Lan dau chay: dang cai playwright, cho 1-2 phut...
%PY% -m pip install playwright
if errorlevel 1 goto fail
goto pwok

:installpdf
echo Dang cai thu vien tao PDF: reportlab va pillow...
%PY% -m pip install reportlab pillow
if errorlevel 1 goto fail
goto pdfok

:nopython
echo Khong tim thay Python dung duoc.
echo Hay cai Python tu https://www.python.org/downloads/ va nho tick "Add Python to PATH".
echo Neu da cai roi: vao Settings, Apps, Advanced app settings, App execution aliases va TAT python.exe cua Microsoft Store.
start https://www.python.org/downloads/
pause
exit /b 1

:fail
echo.
echo ==== CO LOI - hay chup man hinh nay gui lai ====
pause
exit /b 1
