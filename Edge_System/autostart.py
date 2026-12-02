"""PC 를 켤 때 Edge 실행기 자동 실행 (Windows 시작프로그램 폴더).

start_focus.bat --install-autostart → 시작프로그램 폴더에 'Focus Edge.cmd' 를 만든다.
  내용: start "Focus Edge" /min "<Edge_System>\\start_focus.bat" --autostart  (창은 최소화로 시작)
start_focus.bat --remove-autostart  → 그 파일을 지운다.
작업 관리자 > 시작프로그램 · 설정 > 앱 > 시작프로그램 에서도 끌 수 있다. 관리자 권한 · 레지스트리 수정 없음.
"""
import os
from pathlib import Path

ENTRY_NAME = 'Focus Edge.cmd'


def startup_dir(env=None):
    """현재 사용자의 시작프로그램 폴더. Windows 가 아니면(APPDATA 없음) None."""
    env = os.environ if env is None else env
    appdata = env.get('APPDATA')
    if not appdata:
        return None
    return Path(appdata) / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'Startup'


def entry_text(bat_path):
    bat = str(Path(bat_path).resolve())
    return ('@echo off\r\n'
            'chcp 65001 >nul\r\n'  # 경로에 한글이 있어도 cmd 가 UTF-8 로 읽도록
            'rem Focus Edge autostart (remove: start_focus.bat --remove-autostart)\r\n'
            f'start "Focus Edge" /min "{bat}" --autostart\r\n')


def install(bat_path, folder=None):
    """등록 → 만든 파일 경로. 폴더를 찾을 수 없으면 None."""
    folder = Path(folder) if folder else startup_dir()
    if folder is None:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    entry = folder / ENTRY_NAME
    entry.write_bytes(entry_text(bat_path).encode('utf-8'))
    return entry


def remove(folder=None):
    """해제 → 지웠으면 True."""
    folder = Path(folder) if folder else startup_dir()
    if folder is None:
        return False
    entry = folder / ENTRY_NAME
    if entry.exists():
        entry.unlink()
        return True
    return False


def is_installed(folder=None):
    folder = Path(folder) if folder else startup_dir()
    return folder is not None and (folder / ENTRY_NAME).exists()
