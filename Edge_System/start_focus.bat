@echo off
rem Focus Edge 실행기: 로그인 후 창 없는 백그라운드 실행기를 띄우고 이 창은 닫힌다 (가상환경 python.exe 를 직접 실행)
rem 옵션: --status / --stop / --enroll / --logout / --install-autostart / --remove-autostart / --foreground
rem                         검증 실험: start_focus.bat --always-measure --log-frames
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

rem 후보 가상환경을 차례로 확인: python.exe 가 있고 필요한 패키지(requests · cv2 · torch)를 import 할 수 있어야 사용
set "PY="
set "TRIED="
for %%V in ("%~dp0venv" "%~dp0.venv" "%~dp0..\venv") do (
    if not defined PY if exist "%%~V\Scripts\python.exe" (
        "%%~V\Scripts\python.exe" -c "import requests, cv2, torch" >nul 2>&1
        if !ERRORLEVEL! == 0 (
            set "PY=%%~V\Scripts\python.exe"
        ) else (
            set "TRIED=!TRIED! %%~V"
        )
    )
)

if not defined PY (
    if defined TRIED (
        echo 가상환경은 있지만 필요한 패키지를 불러올 수 없습니다:!TRIED!
        echo 그 가상환경에서 아래 명령으로 다시 설치해 주세요:
        echo     ^<가상환경^>\Scripts\python.exe -m pip install -r requirements.txt
    ) else (
        echo 가상환경^(venv^)을 찾을 수 없습니다.
    )
    echo.
    echo 처음 한 번만 아래 명령으로 만들어 주세요 ^(명령 프롬프트에서 Edge_System 폴더로 이동한 뒤^):
    echo     python -m venv venv
    echo     venv\Scripts\python.exe -m pip install -r requirements.txt
    echo.
    echo 만든 뒤 start_focus.bat 을 다시 실행하세요.
    echo.
    pause
    exit /b 1
)

"%PY%" "%~dp0focus_launcher.py" %*
set "CODE=%ERRORLEVEL%"

rem 오류로 끝났을 때만 창을 멈춰 안내를 읽을 수 있게 (정상이면 바로 닫힘)
if not "%CODE%"=="0" (
    echo.
    pause
)
exit /b %CODE%
