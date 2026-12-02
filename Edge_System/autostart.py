"""PC 를 켤 때 Edge 실행기 자동 실행 — 창 없이 (Windows 시작프로그램 폴더).

start_focus.bat --install-autostart → 시작프로그램 폴더에 'Focus Edge.vbs' 를 만든다.
  내용: pythonw.exe focus_launcher.py --background 를 창 없이(0) 실행 — 콘솔 창이 깜빡이지도 않는다
start_focus.bat --remove-autostart  → 그 파일을 지운다 (예전 버전의 'Focus Edge.cmd' 도 함께).
작업 관리자 > 시작프로그램 · 설정 > 앱 > 시작프로그램 에서도 끌 수 있다. 관리자 권한 · 레지스트리 수정 없음.
"""
import os
from pathlib import Path

ENTRY_NAME = 'Focus Edge.vbs'
OLD_ENTRIES = ('Focus Edge.cmd',)   # 이전 버전 (최소화 콘솔 창)


def startup_dir(env=None):
    """현재 사용자의 시작프로그램 폴더. Windows 가 아니면(APPDATA 없음) None."""
    env = os.environ if env is None else env
    appdata = env.get('APPDATA')
    if not appdata:
        return None
    return Path(appdata) / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'Startup'


def entry_text(launcher, pythonw):
    """VBScript: 따옴표는 두 번 써서 이스케이프. Run(명령, 0=창 숨김, False=기다리지 않음)."""
    launcher, pythonw = str(Path(launcher).resolve()), str(Path(pythonw))
    command = f'""{pythonw}"" ""{launcher}"" --background'
    return ("' Focus Edge autostart (remove: start_focus.bat --remove-autostart)\r\n"
            f'CreateObject("WScript.Shell").Run "{command}", 0, False\r\n')


def install(launcher, pythonw, folder=None):
    """등록 → 만든 파일 경로. 폴더를 찾을 수 없으면 None. VBScript 는 UTF-16 으로 저장 (한글 경로도 그대로)."""
    folder = Path(folder) if folder else startup_dir()
    if folder is None:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    for old in OLD_ENTRIES:
        (folder / old).unlink(missing_ok=True)
    entry = folder / ENTRY_NAME
    entry.write_text(entry_text(launcher, pythonw), encoding='utf-16')
    return entry


def remove(folder=None):
    """해제 → 지웠으면 True (예전 .cmd 항목도 지운다)."""
    folder = Path(folder) if folder else startup_dir()
    if folder is None:
        return False
    removed = False
    for name in (ENTRY_NAME, *OLD_ENTRIES):
        if (folder / name).exists():
            (folder / name).unlink()
            removed = True
    return removed


def is_installed(folder=None):
    folder = Path(folder) if folder else startup_dir()
    return folder is not None and any((folder / n).exists() for n in (ENTRY_NAME, *OLD_ENTRIES))
