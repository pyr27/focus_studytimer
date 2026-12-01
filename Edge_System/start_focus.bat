@echo off
rem Focus Edge 더블클릭 실행: 가상환경(venv)을 찾아 켜고 focus_launcher.py 실행
rem 옵션은 그대로 전달 (예: start_focus.bat --always-measure --log-frames)
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "VENV="
if exist "%~dp0venv\Scripts\activate.bat" set "VENV=%~dp0venv"
if not defined VENV if exist "%~dp0.venv\Scripts\activate.bat" set "VENV=%~dp0.venv"
if not defined VENV if exist "%~dp0..\venv\Scripts\activate.bat" set "VENV=%~dp0..\venv"

if not defined VENV (
    echo 가상환경(venv^)을 찾을 수 없습니다.
    echo.
    echo 처음 한 번만 아래 명령으로 만들어 주세요 ^(명령 프롬프트에서 Edge_System 폴더로 이동한 뒤^):
    echo     python -m venv venv
    echo     venv\Scripts\activate
    echo     pip install -r requirements.txt
    echo.
    echo 만든 뒤 start_focus.bat 을 다시 더블클릭하세요.
    echo.
    pause
    exit /b 1
)

call "%VENV%\Scripts\activate.bat"
python "%~dp0focus_launcher.py" %*
set "CODE=%ERRORLEVEL%"

echo.
pause
exit /b %CODE%
