@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem Find Python (py launcher first, then python)
set "PY="
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY goto nopython

rem Install packages on first run
%PY% -c "import flask, markdown, openpyxl, reportlab, hwpx" >nul 2>&1
if errorlevel 1 %PY% -m pip install -r requirements.txt

rem Open the app in the browser (refresh if it opens before the server is up)
start "" "http://127.0.0.1:5174/"

echo ODA 수요 검토 작업대 : http://127.0.0.1:5174
echo 이 창을 닫으면 프로그램이 꺼집니다.
%PY% -I webapp\app.py
pause
exit /b 0

:nopython
echo 파이썬을 찾지 못했습니다. python.org 에서 3.11 이상을 설치한 뒤 다시 실행하세요.
pause
exit /b 1
