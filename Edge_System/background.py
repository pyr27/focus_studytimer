"""상주 실행기를 창 없이(백그라운드) 돌리기 — 로그 · 실행 상태 · 끄기.

- 백그라운드 실행: pythonw.exe focus_launcher.py --background (콘솔 창 없음)
- 진행 상황: Edge_System/logs/launcher.log (1MB 넘으면 launcher.log.1 로 넘기고 새로)
- 실행 상태: logs/launcher.state.json {pid, state, since, username, host, ...} — 토큰 · 비밀번호는 넣지 않는다
- 끄기: logs/launcher.stop 파일을 만들면 실행기가 진행 중 세션을 저장 · 카메라를 놓고 스스로 끝난다 (start_focus.bat --stop)
  STOP_WAIT_SEC 안에 안 끝날 때만 강제 종료
- 비정상 종료 추적 (12/4 로그 없이 사라진 문제): faulthandler(파이썬 밖 크래시) · 처리 안 된 예외(메인 · 스레드)를
  launcher.log 에 남기고, 정상적으로 끝나면 '[실행기] 프로세스 종료' 한 줄을 남긴다 → 이 줄 없이 로그가 끊기면
  밖에서 강제로 꺼진 것 (작업 관리자 · 로그오프 · 전원). 상태 파일에는 마지막 활동 시각(last_activity)을 남긴다
"""
import atexit
import faulthandler
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

EDGE_DIR = Path(__file__).resolve().parent
ON_WINDOWS = os.name == 'nt'   # 테스트는 이 값을 바꿔치기한다 (os.name 을 바꾸면 pathlib 까지 Windows 로 착각)
LOG_DIR = Path(os.environ.get('FOCUS_STATE_DIR') or EDGE_DIR / 'logs')  # 개발 · 확인용으로 바꿀 수 있음
LOG_FILE = LOG_DIR / 'launcher.log'
STATE_FILE = LOG_DIR / 'launcher.state.json'
STOP_FILE = LOG_DIR / 'launcher.stop'
LOG_MAX_BYTES = 1_000_000
STOP_WAIT_SEC = 20
STATE_LABELS = {'starting': '시작하는 중', 'idle': '대기 중 (카메라 꺼짐)', 'measuring': '측정 중 (카메라 켜짐)',
                'offline': '대기 중 (서버 연결 안 됨)', 'login_required': '로그인 필요', 'stopped': '꺼짐'}


# ---------------------------------------------------------------------- 로그
class _Tee:
    """백그라운드(pythonw)에서는 콘솔이 없으므로 print 를 로그 파일로. 줄마다 시각을 붙인다.
    console 이 있으면(--foreground) 화면에도 그대로 쓴다."""

    def __init__(self, f, console=None):
        self.f, self.console, self._bol = f, console, True

    def write(self, text):
        for part in text.splitlines(keepends=True):
            if self._bol and part.strip():
                self.f.write(time.strftime('%Y-%m-%d %H:%M:%S '))
            self.f.write(part)
            self._bol = part.endswith('\n')
        self.f.flush()
        if self.console is not None:
            try:
                self.console.write(text)
                self.console.flush()
            except (OSError, ValueError):   # 콘솔 창이 닫혀도 로그 파일은 계속
                self.console = None
        return len(text)

    def flush(self):
        self.f.flush()

    def isatty(self):
        return False


def redirect_output(log_file=LOG_FILE, max_bytes=LOG_MAX_BYTES, console=None):
    """stdout · stderr → 로그 파일 (크면 하나 돌려 놓고 새로). console 을 주면 화면에도 (--foreground)."""
    log_file = Path(log_file)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    if log_file.exists() and log_file.stat().st_size > max_bytes:
        log_file.replace(log_file.with_name(log_file.name + '.1'))
    f = open(log_file, 'a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = _Tee(f, console)
    return f


_crash_log = None   # faulthandler 가 쓰는 파일 — 프로세스가 끝날 때까지 열어 둔다


def install_crash_logging(log_f, out=None):
    """비정상 종료 원인을 로그에 남긴다.
    - faulthandler: 파이썬 밖 크래시(접근 위반 등 · torch/OpenCV 네이티브 코드)의 스택을 log_f 에 직접
    - sys.excepthook · threading.excepthook: 처리 안 된 예외 (메인 · 백그라운드 스레드) 를 traceback 과 함께
    - 정상 종료(예외로 끝난 경우 포함)면 '[실행기] 프로세스 종료' — 이 줄 없이 끊기면 밖에서 강제로 꺼진 것"""
    global _crash_log
    out = out or (lambda msg: print(msg, flush=True))
    _crash_log = log_f
    faulthandler.enable(file=log_f, all_threads=True)
    pid = os.getpid()

    def on_exception(exc_type, exc, tb):
        out(f'[실행기] 처리되지 않은 예외로 종료 (pid {pid}): {exc_type.__name__}: {exc}\n'
            + ''.join(traceback.format_exception(exc_type, exc, tb)).rstrip())

    def on_thread_exception(args):
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread else '?'
        out(f'[실행기] 스레드 {name} 에서 처리되지 않은 예외: {args.exc_type.__name__}: {args.exc_value}\n'
            + ''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)).rstrip())

    sys.excepthook = on_exception
    threading.excepthook = on_thread_exception
    atexit.register(lambda: out(f'[실행기] 프로세스 종료 (pid {pid})'))
    out(f'[실행기] 비정상 종료 기록 켜짐 (faulthandler · 예외 훅, pid {pid})')


# ---------------------------------------------------------------------- 실행 상태
def write_state(state, state_file=STATE_FILE, **extra):
    now = time.strftime('%Y-%m-%d %H:%M:%S')
    data = dict(read_state(state_file) or {}, pid=os.getpid(), state=state, since=now, last_activity=now)
    data.update({k: v for k, v in extra.items() if k not in ('token', 'password')})
    state_file = Path(state_file)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_file.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(state_file)
    return data


def note_activity(state_file=STATE_FILE):
    """살아 있다는 표시: 상태 파일의 last_activity 만 지금으로 (이 프로세스가 쓴 상태일 때만). 대기 중 10분마다."""
    data = read_state(state_file)
    if not data or data.get('pid') != os.getpid():
        return None
    data['last_activity'] = time.strftime('%Y-%m-%d %H:%M:%S')
    state_file = Path(state_file)
    tmp = state_file.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(state_file)
    return data


def read_state(state_file=STATE_FILE):
    try:
        data = json.loads(Path(state_file).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def pid_alive(pid):
    """프로세스가 살아 있는지. Windows 는 OpenProcess · GetExitCodeProcess (os.kill(pid, 0) 은 Windows 에서 Ctrl+C 를 보내므로 쓰지 않음)."""
    if not pid or int(pid) <= 0:
        return False
    pid = int(pid)
    if ON_WINDOWS:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def running(state_file=STATE_FILE, alive=pid_alive):
    """실행 중이면 상태 dict, 아니면 None."""
    data = read_state(state_file)
    if data and data.get('state') != 'stopped' and alive(data.get('pid')):
        return data
    return None


def describe(data):
    if not data:
        return '실행 중이 아니에요.'
    label = STATE_LABELS.get(data.get('state'), data.get('state'))
    who = f" · {data['username']} @ {data['host']}" if data.get('username') else ''
    extra = f" · 모델 준비 {data['model_load_sec']:.1f}s" if isinstance(data.get('model_load_sec'), (int, float)) else ''
    hint = f"\n  안내: {data['hint']}" if data.get('hint') else ''
    seen = f"\n  마지막 활동: {data['last_activity']}" if data.get('last_activity') else ''
    return f"실행 중 — {label} (pid {data['pid']}, {data.get('since', '')} 부터){who}{extra}{seen}{hint}"


def describe_stopped(data):
    """실행 중이 아닐 때 --status: 마지막 기록. 'stopped' 가 아닌데 프로세스가 없으면 비정상 종료로 본다."""
    if not data:
        return '실행 중이 아니에요.'
    last = data.get('last_activity') or data.get('since', '?')
    if data.get('state') == 'stopped':
        return f"실행 중이 아니에요. (마지막 종료 {data.get('since', '?')} · 마지막 활동 {last})"
    label = STATE_LABELS.get(data.get('state'), data.get('state'))
    return (f"실행 중이 아니에요. 마지막 기록은 '{label}' (pid {data.get('pid')}, 마지막 활동 {last}) — "
            f"정상 종료 기록이 없어 비정상 종료로 보여요. 로그: {LOG_FILE}")


# ---------------------------------------------------------------------- 시작 · 끄기
def pythonw_path(python=sys.executable):
    """창 없는 파이썬 (python.exe 옆의 pythonw.exe). 없으면 python 그대로."""
    p = Path(python)
    w = p.with_name('pythonw.exe' if p.name.lower().startswith('python') and ON_WINDOWS else p.name)
    return str(w if w.exists() else p)


def spawn_background(launcher, env, python=None, popen=subprocess.Popen):
    """창 없이 실행기 시작 (이 콘솔과 분리). env 에는 토큰이 들어갈 수 있음 (프로세스 환경변수 — 파일 · 명령줄 아님)."""
    cmd = [python or pythonw_path(), str(launcher), '--background']
    flags = 0
    if ON_WINDOWS:
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    return popen(cmd, cwd=str(EDGE_DIR), env=env, creationflags=flags, close_fds=True,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def request_stop(stop_file=STOP_FILE):
    Path(stop_file).parent.mkdir(parents=True, exist_ok=True)
    Path(stop_file).touch()


def stop_requested(stop_file=STOP_FILE):
    return Path(stop_file).exists()


def clear_stop(stop_file=STOP_FILE):
    Path(stop_file).unlink(missing_ok=True)


def kill(pid):
    if ON_WINDOWS:
        subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        os.kill(int(pid), 9)


def stop(state_file=STATE_FILE, stop_file=STOP_FILE, wait_sec=STOP_WAIT_SEC, alive=pid_alive, sleep=time.sleep,
         kill_fn=kill):
    """실행 중인 실행기 끄기 → 'not_running' | 'stopped' | 'killed'."""
    data = running(state_file, alive)
    if not data:
        clear_stop(stop_file)
        return 'not_running'
    request_stop(stop_file)
    deadline = time.monotonic() + wait_sec
    while time.monotonic() < deadline:
        if not alive(data['pid']):
            clear_stop(stop_file)
            return 'stopped'
        sleep(0.3)
    kill_fn(data['pid'])
    clear_stop(stop_file)
    write_state('stopped', state_file)
    return 'killed'
