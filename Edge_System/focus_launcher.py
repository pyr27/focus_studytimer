"""Focus Edge 실행기 — 상주 방식, 창 없이 백그라운드 (start_focus.bat · PC 켤 때 자동 실행 → 이 파일).

start_focus.bat (더블클릭)
  로그인(저장된 토큰, 없으면 서버 주소 · 아이디 · 비밀번호를 한 번 묻고 Windows 자격 증명 관리자에 저장)
  → 창 없는 백그라운드 실행기를 띄우고 창은 바로 닫힌다. 진행 상황은 Edge_System/logs/launcher.log
백그라운드 실행기 (--background)
  1. 시작하자마자 torch · YOLO 모델을 미리 불러 둔다 (edge_engine.MeasureEngine). 카메라는 닫혀 있다
  2. 대기: 2초마다 GET /api/control/ 확인 + PUT /api/status/ (대시보드 · 앱에 '대기 중')
  3. 측정을 켜면 카메라만 열어 바로 측정 (실행기가 이미 enabled=true 를 확인했으므로 다시 기다리지 않음).
     단계별 시간(감지 · 모델 · 카메라 열기 · 첫 프레임)을 로그에
  4. 측정을 끄면 MeasureGate 가 세션을 닫아 전송 → 카메라 해제 → 대기. 사용자 조작 없이 몇 번이든 반복
start_focus.bat --stop / --status / --enroll / --logout / --install-autostart / --remove-autostart / --foreground
검증 실험 (예전과 같음): --always-measure · --log-frames → 로그인 뒤 바로 detect.py (즉시 카메라 · 측정)

비밀번호는 저장하지 않고, 토큰은 OS 자격 증명 저장소와 실행 중인 프로세스의 메모리 · 환경변수에만 있다
(저장소 폴더 · 설정 파일 · 로그 · 명령줄에 남지 않음).
"""
import argparse
import getpass
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import autostart
import background
from credentials import TokenStore

EDGE_DIR = Path(__file__).resolve().parent
LAUNCHER_PATH = Path(__file__).resolve()
CONFIG_PATH = Path(os.environ.get('FOCUS_CONFIG') or EDGE_DIR / 'launcher_config.json')  # 개발 · 확인용으로 바꿀 수 있음
FACES_DIR = EDGE_DIR / 'faces'  # enroll_face.py 가 저장하고 presence.py 가 읽는 곳
BAT_PATH = EDGE_DIR / 'start_focus.bat'
DEFAULT_HOST = 'https://pyr.pythonanywhere.com'
CONFIG_KEYS = ('host', 'username')  # 파일에 저장하는 값은 이 둘뿐 (비밀번호 · 토큰 저장 안 함)
REQUIRED_MODULES = {'requests': 'requests', 'cv2': 'opencv-contrib-python', 'torch': 'torch'}
POLL_SEC = 2.0                      # 대기 중 제어값 확인 간격 (예전 5초)
HEARTBEAT_SEC = 600                 # 대기 · 측정 중에도 10분마다 '살아 있음' 한 줄 (언제 꺼졌는지 알 수 있게, 12/4)
RETRY_AFTER_ERROR_SEC = 10          # 카메라를 못 열었을 때 다시 시도하기 전 대기
START_WAIT_SEC = 15                 # 더블클릭 후 백그라운드가 떴는지 확인하는 시간


# ---------------------------------------------------------------- 설정 파일
def load_config(path=CONFIG_PATH):
    """저장된 서버 주소 · 아이디. 파일이 없거나 깨졌으면 빈 dict."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k in CONFIG_KEYS if isinstance(data.get(k), str) and data[k].strip()}


def save_config(cfg, path=CONFIG_PATH):
    """host · username 만 저장한다 (다른 키가 들어와도 버림 → 비밀번호 · 토큰이 실수로 저장되지 않음)."""
    data = {k: cfg[k] for k in CONFIG_KEYS if cfg.get(k)}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return data


def normalize_host(text):
    """'pyr.pythonanywhere.com/' → 'https://pyr.pythonanywhere.com'. 로컬 주소는 http."""
    host = text.strip().rstrip('/')
    if host and '://' not in host:
        local = host.startswith(('127.', 'localhost', '10.', '192.168.'))
        host = ('http://' if local else 'https://') + host
    return host


# ---------------------------------------------------------------- 얼굴 등록 여부
def has_face(username, faces_dir=FACES_DIR):
    """faces/<username>.yml 이 있고 비어 있지 않으면 등록된 것."""
    if not username or any(c in username for c in '/\\:'):
        return False
    model = Path(faces_dir) / f'{username}.yml'
    return model.is_file() and model.stat().st_size > 0


# ---------------------------------------------------------------- 서버 (로그인 · 제어값 · 상태)
def obtain_token(host, username, password, timeout=10):
    """POST /api-token-auth/ → (토큰 또는 None, 실패 이유 한국어)."""
    import requests
    try:
        res = requests.post(host + '/api-token-auth/', data={'username': username, 'password': password},
                            timeout=timeout)
    except requests.exceptions.Timeout:
        return None, f'서버 응답이 너무 늦습니다 ({host}). 잠시 후 다시 시도하세요.'
    except requests.exceptions.InvalidURL:
        return None, f'서버 주소 형식이 올바르지 않습니다: {host}'
    except requests.RequestException:
        return None, f'서버에 연결할 수 없습니다 ({host}). 서버 주소와 인터넷 연결을 확인하세요.'
    if res.status_code in (400, 401):
        return None, '아이디 또는 비밀번호가 올바르지 않습니다.'
    if res.status_code in (404, 405):
        return None, f'로그인 주소를 찾을 수 없습니다. 서버 주소가 맞는지 확인하세요 ({host}).'
    if res.status_code >= 500:
        return None, f'서버 오류입니다 (HTTP {res.status_code}). 잠시 후 다시 시도하세요.'
    if res.status_code != 200:
        return None, f'로그인에 실패했습니다 (HTTP {res.status_code}).'
    try:
        token = res.json().get('token')
    except (ValueError, AttributeError):
        token = None
    if not token:
        return None, f'Focus 서버의 응답이 아닙니다. 서버 주소를 확인하세요 ({host}).'
    return token, ''


def check_login(host, username, password, timeout=10):
    """(성공 여부, 실패 이유) — obtain_token 의 예전 형태."""
    token, reason = obtain_token(host, username, password, timeout)
    return bool(token), reason


OK, UNAUTHORIZED, OFFLINE = 'ok', 'unauthorized', 'offline'


def get_control(host, token, timeout=8):
    """GET /api/control/ → (enabled 또는 None, OK | UNAUTHORIZED | OFFLINE, enabled_changed_at epoch 또는 None)."""
    import requests
    try:
        res = requests.get(host + '/api/control/', headers={'Authorization': f'Token {token}',
                                                             'Accept': 'application/json'}, timeout=timeout)
    except requests.RequestException:
        return None, OFFLINE, None
    if res.status_code in (401, 403):
        return None, UNAUTHORIZED, None
    if res.status_code != 200:
        return None, OFFLINE, None
    try:
        body = res.json()
        value = body.get('enabled')
    except (ValueError, AttributeError):
        return None, OFFLINE, None
    if not isinstance(value, bool):
        return None, OFFLINE, None
    return value, OK, parse_ts(body.get('enabled_changed_at'))


def parse_ts(text):
    """ISO 8601 → epoch (없거나 형식이 틀리면 None)."""
    if not text:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(text).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def idle_status(hint=''):
    """대기 중 PUT /api/status/ 본문 — presence.idle_status(measuring=False) 와 같은 값 (영상 · 사진 없음) + 안내."""
    return {'state': 'IDLE', 'measuring': False, 'session_started_at': None,
            'present_sec': 0.0, 'distracted_sec': 0.0, 'focus_sec': 0.0, 'hint': hint}


def put_status(host, token, body, timeout=8):
    """PUT /api/status/ → OK | UNAUTHORIZED | OFFLINE. 대시보드 · 앱이 'Edge 꺼짐' 대신 '대기 중'으로 보이게."""
    import requests
    try:
        res = requests.put(host + '/api/status/', json=body, headers={'Authorization': f'Token {token}'},
                           timeout=timeout)
    except requests.RequestException:
        return OFFLINE
    if res.status_code in (401, 403):
        return UNAUTHORIZED
    return OK if res.status_code < 400 else OFFLINE


# ---------------------------------------------------------------- detect.py (검증 실험 경로)
def build_env(base_env, host, username, token, always_measure=False, log_frames=False):
    """detect.py 에 넘길 환경변수. 인증은 토큰(BLOG_TOKEN)만 — 비밀번호는 넘기지 않는다."""
    env = dict(base_env)
    env.pop('BLOG_PASS', None)
    env.update(BLOG_HOST=host, BLOG_USER=username, BLOG_TOKEN=token,
               REMOTE_CONTROL='0' if always_measure else '1', PYTHONIOENCODING='utf-8')
    if log_frames:
        env['LOG_FRAMES'] = '1'
    return env


def detect_command(source=0, python=sys.executable):
    return [python, str(EDGE_DIR / 'detect.py'), '--weights', str(EDGE_DIR / 'yolov5s.pt'), '--source', str(source)]


ENROLL_GUIDE = '창의 안내에 따라 정면 → 왼쪽 · 오른쪽 → 살짝 숙이기 → 공부하는 자세 순서로 찍어요'  # enroll_face.py STAGES (#15)


def enroll_command(username, source=0, python=sys.executable, append=False):
    cmd = [python, str(EDGE_DIR / 'enroll_face.py'), '--name', username, '--source', str(source)]
    return cmd + ['--append'] if append else cmd


def run_child(cmd, cwd=None, env=None, **_):
    """자식 프로세스 실행 → 종료 코드. Ctrl+C 는 같은 창의 자식도 받으므로, 자식이 남은 기록을 정리하고 끝날 때까지 기다린다."""
    proc = subprocess.Popen(cmd, cwd=cwd, env=env)
    while True:
        try:
            return proc.wait()
        except KeyboardInterrupt:
            print('\n종료하는 중입니다. 남은 기록을 정리하고 있어요...')
            try:
                return proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                return proc.wait()
            except KeyboardInterrupt:
                continue


def missing_modules():
    return [pkg for mod, pkg in REQUIRED_MODULES.items() if importlib.util.find_spec(mod) is None]


# ---------------------------------------------------------------- 대화 흐름 · 로그인
def ask(input_fn, label, default=''):
    shown = f'{label} [{default}]: ' if default else f'{label}: '
    return input_fn(shown).strip() or default


def login_loop(cfg, input_fn=input, getpass_fn=getpass.getpass, token_fn=obtain_token, out=print):
    """로그인에 성공할 때까지 묻는다 → (host, username, token). 비밀번호는 이 함수 밖으로 나가지 않는다."""
    host, username = cfg.get('host', DEFAULT_HOST), cfg.get('username', '')
    while True:
        host = normalize_host(ask(input_fn, '서버 주소', host))
        username = ask(input_fn, '아이디', username)
        if not host or not username:
            out('서버 주소와 아이디를 입력하세요.\n')
            continue
        password = getpass_fn('비밀번호 (입력해도 화면에 표시되지 않습니다): ')
        if not password:
            out('비밀번호를 입력하세요.\n')
            continue
        out('로그인 확인 중...')
        token, reason = token_fn(host, username, password)
        del password
        if token:
            out(f'로그인 성공: {username} @ {host}\n')
            return host, username, token
        out(f'로그인 실패: {reason}\n다시 입력하세요. (그만두려면 Ctrl+C)\n')


class Session:
    """로그인 상태 (host · username · token). 토큰은 메모리 · 자격 증명 저장소에만."""

    def __init__(self, host, username, token):
        self.host, self.username, self.token = host, username, token


def _check_stored(control_fn, host, token):
    result = control_fn(host, token)
    return result[1]


def authenticate(config_path, store, input_fn=input, getpass_fn=getpass.getpass, token_fn=obtain_token,
                 control_fn=get_control, out=print):
    """저장된 토큰이 있으면 그걸로 (서버가 거부하면 지우고 다시 로그인), 없으면 비밀번호로 로그인 → Session."""
    cfg = load_config(config_path)
    host, username = cfg.get('host'), cfg.get('username')
    if host and username and store.available:
        token = store.get(host, username)
        if token:
            status = _check_stored(control_fn, host, token)
            if status == UNAUTHORIZED:
                store.delete(host, username)
                out('저장된 로그인이 만료되었어요 (서버가 거부). 다시 로그인해 주세요.\n')
            else:
                if status == OFFLINE:
                    out('서버에 연결할 수 없어요 — 저장된 로그인으로 기다리면서 다시 시도할게요.')
                out(f'저장된 로그인 사용: {username} @ {host}  (지우려면 start_focus.bat --logout)\n')
                return Session(host, username, token)
    return relogin(cfg, config_path, store, input_fn, getpass_fn, token_fn, out)


def relogin(cfg, config_path, store, input_fn=input, getpass_fn=getpass.getpass, token_fn=obtain_token, out=print):
    host, username, token = login_loop(cfg, input_fn, getpass_fn, token_fn, out)
    save_config({'host': host, 'username': username}, config_path)
    if store.set(host, username, token):
        out('로그인을 Windows 자격 증명 관리자에 저장했어요. 다음부터는 비밀번호를 묻지 않아요. (지우기: start_focus.bat --logout)\n')
    elif not store.available:
        out('로그인을 저장할 수 없는 환경이에요 (keyring 없음) — 다음에도 비밀번호를 물어요.\n')
    return Session(host, username, token)


def session_without_prompt(config_path, store, env=None):
    """백그라운드용: 입력 없이 로그인 (넘겨받은 BLOG_TOKEN → 자격 증명 저장소). 없으면 None."""
    env = os.environ if env is None else env
    cfg = load_config(config_path)
    host, username = cfg.get('host'), cfg.get('username')
    if not (host and username):
        return None
    token = env.pop('BLOG_TOKEN', None) or store.get(host, username)   # 넘겨받은 토큰은 환경에서 지운다
    return Session(host, username, token) if token else None


def ensure_face(username, source, input_fn=input, run_fn=run_child, faces_dir=FACES_DIR, out=print, ask_retry=True):
    """얼굴 모델이 없으면 등록. 등록됐으면 True, 사용자가 그만두면(또는 ask_retry=False 이고 실패하면) False."""
    while not has_face(username, faces_dir):
        out(f'"{username}" 으로 등록된 얼굴이 없습니다. 얼굴을 등록합니다 — ' + ENROLL_GUIDE)
        out('카메라 창이 뜨면 정면을 보고 고개를 천천히 조금씩 돌려 주세요. (s: 바로 저장, q: 취소)\n')
        run_fn(enroll_command(username, source), cwd=str(EDGE_DIR))
        if has_face(username, faces_dir):
            out('얼굴 등록 완료.\n')
            break
        if not ask_retry:
            return False
        again = ask(input_fn, '얼굴 등록에 실패했습니다. 다시 시도할까요? (Y/n)', 'y')
        if again.lower() not in ('y', 'yes', 'ㅛ'):
            return False
    return True


# ---------------------------------------------------------------- 상주 루프
class Resident:
    """대기 ↔ 측정. 모델은 engine 이 미리 불러 두고, 측정은 이 프로세스 안에서 (카메라만 열고 닫는다).
    네트워크 · 엔진 · 시간 함수를 주입받아 단위 테스트할 수 있다."""

    def __init__(self, session, engine, client, source=0, run_fn=run_child, control_fn=get_control,
                 status_fn=put_status, stop_event=None, wall=time.time, faces_dir=FACES_DIR, out=print,
                 on_unauthorized=None, state_fn=None, poll_sec=POLL_SEC, stop_file=None, heartbeat_sec=HEARTBEAT_SEC,
                 activity_fn=None, clock=time.monotonic):
        self.s, self.engine, self.client, self.source = session, engine, client, source
        self.run_fn, self.control_fn, self.status_fn = run_fn, control_fn, status_fn
        self.stop_event = stop_event or threading.Event()
        self.wall, self.faces_dir, self.out = wall, faces_dir, out
        self.on_unauthorized = on_unauthorized          # () -> Session (다시 로그인) 또는 None (그만)
        self.state_fn = state_fn or (lambda state, **kw: None)
        self.poll_sec = poll_sec
        self.stop_file = stop_file
        self.offline = False
        self.face_failed = False                        # 얼굴 등록 실패 → 측정이 꺼졌다 다시 켜질 때까지 재시도 안 함
        self.measurements = 0
        self.last_timer = None
        self.heartbeat_sec, self.clock = heartbeat_sec, clock
        self.activity_fn = activity_fn or (lambda: None)   # 상태 파일 last_activity 갱신 (--status 에 표시)
        self._beat_at = clock()

    def heartbeat(self, line):
        """heartbeat_sec 마다 한 줄 + 마지막 활동 시각 갱신. 로그가 어디서 끊겼는지로 꺼진 시각을 10분 안으로 좁힌다."""
        now = self.clock()
        if now - self._beat_at < self.heartbeat_sec:
            return False
        self._beat_at = now
        self.out(f'{line} (pid {os.getpid()})')
        self.activity_fn()
        return True

    def intro(self):
        self.out('-' * 56)
        self.out('대기 중 — 카메라는 꺼져 있어요. 앱 또는 웹에서 [측정 시작]을 누르면 켜져요.')
        self.out(f'{self.poll_sec:g}초마다 확인하고, 모델은 미리 불러 둬서 켜지는 데 몇 초면 돼요.')
        self.out('측정을 끄면 진행 중 세션을 저장하고 카메라를 꺼요.')
        self.out('-' * 56 + '\n')

    def wait(self, sec):
        """sec 동안 기다리되 끄기 요청이 오면 바로 깬다."""
        end = time.monotonic() + sec
        while not self.stopping() and time.monotonic() < end:
            self.stop_event.wait(min(0.5, max(0.0, end - time.monotonic())))

    def stopping(self):
        if self.stop_file is not None and Path(self.stop_file).exists():
            self.stop_event.set()
        return self.stop_event.is_set()

    def step(self):
        """제어값 1번 확인 → 'idle' | 'measured' | 'offline' | 'relogin' | 'stop'."""
        if self.stopping():
            return 'stop'
        self.heartbeat('[대기] 서버 연결 안 됨 · 다시 시도하는 중' if self.offline else '[대기] 대기 중 (카메라 꺼짐)')
        enabled, status, changed_at = (tuple(self.control_fn(self.s.host, self.s.token)) + (None,))[:3]
        if status == UNAUTHORIZED:
            return self.handle_unauthorized()
        if status == OFFLINE:
            if not self.offline:
                self.out('[대기] 서버에 연결할 수 없어요 → 다시 시도하는 중 (카메라는 꺼진 채로)')
                self.state_fn('offline')
            self.offline = True
            self.wait(self.poll_sec)
            return 'offline'
        if self.offline:
            self.out('[대기] 서버 연결 복구')
            self.offline = False
            self.state_fn('idle')
        if not enabled:
            self.face_failed = False
            if self.status_fn(self.s.host, self.s.token, idle_status(self.engine.hint)) == UNAUTHORIZED:
                return self.handle_unauthorized()
            self.wait(self.poll_sec)
            return 'idle'
        if self.face_failed:
            self.wait(self.poll_sec)
            return 'idle'
        return self.measure(changed_at)

    def measure(self, changed_at=None):
        if not has_face(self.s.username, self.faces_dir):
            self.out('[측정] 얼굴이 등록돼 있지 않아 먼저 얼굴을 등록합니다.')
            if not ensure_face(self.s.username, self.source, run_fn=self.run_fn, faces_dir=self.faces_dir,
                               out=self.out, ask_retry=False):
                self.out('[측정] 얼굴 등록이 끝나지 않았어요. 앱 · 웹에서 측정을 껐다가 다시 켜면 다시 등록해요.')
                self.face_failed = True
                return 'idle'
        detect_sec = max(0.0, self.wall() - changed_at) if changed_at else None
        self.status_fn(self.s.host, self.s.token, idle_status())   # 아직 측정 전 → 앱 · 웹은 '카메라 켜는 중'
        self.out('[측정] 측정 시작을 감지했어요 → 카메라를 여는 중')
        self.state_fn('measuring')

        def on_status(timer):
            self.last_timer = timer
            self.state_fn('measuring', last_start=timer.line(), last_start_sec=round(timer.total, 1))
        done = threading.Event()
        watcher = threading.Thread(target=self._watch_stop, args=(done,), name='stop-watch', daemon=True)
        watcher.start()
        try:
            result = self.engine.measure(self.client, self.s.username, self.stop_event, detect_sec=detect_sec,
                                         on_status=on_status)
        finally:
            done.set()
        self.measurements += 1
        if result == 'stop':
            self.stop_event.set()
            return 'stop'
        self.state_fn('idle', hint=self.engine.hint)
        if result == 'error':
            self.out(f'[측정] 카메라를 쓰지 못했어요. {RETRY_AFTER_ERROR_SEC}초 뒤 다시 시도해요.')
            self.wait(RETRY_AFTER_ERROR_SEC)
        else:
            self.out('[대기] 측정이 끝나 카메라를 껐어요. 다시 대기 중이에요.\n')
        self.status_fn(self.s.host, self.s.token, idle_status(self.engine.hint))
        return 'measured'

    def _watch_stop(self, done, interval=0.5):
        """측정 중에도 끄기 요청(--stop · --logout 의 정지 파일)을 본다 → stop_event 를 세워 측정 루프가 세션을 닫고 끝나게.
        예전엔 측정 루프가 정지 파일을 보지 않아 20초 뒤 강제 종료되며 진행 중 세션을 잃었다."""
        while not done.is_set() and not self.stopping():
            self.heartbeat('[측정] 측정 중 (카메라 켜짐)')
            done.wait(interval)

    def handle_unauthorized(self):
        self.out('[대기] 서버가 저장된 로그인을 거부했어요 (만료).')
        new = self.on_unauthorized() if self.on_unauthorized else None
        if new is None:
            self.state_fn('login_required')
            return 'stop'
        self.s = new
        self.client.token = new.token
        return 'relogin'

    def run(self, max_steps=None):
        self.intro()
        steps = 0
        while max_steps is None or steps < max_steps:
            if self.step() == 'stop':
                return 1 if self.state_is_login_required() else 0
            steps += 1
        return 0

    def state_is_login_required(self):
        return not self.stop_event.is_set()


# ---------------------------------------------------------------- 실행 모드
def make_engine_and_client(session, source, out, on_loaded=None):
    """실제 엔진 (torch · YOLO 를 백그라운드 스레드에서 미리 불러 둠) + 토큰 ApiClient (실행기 안에서 1개)."""
    from api_client import ApiClient
    from edge_engine import MeasureEngine
    engine = MeasureEngine(source=source, out=out, on_loaded=on_loaded)
    engine.start_loading()
    client = ApiClient(host=session.host, username=session.username, token=session.token)
    return engine, client


def run_resident(session, args, out, store, config_path, stop_file, interactive, input_fn=input,
                 getpass_fn=getpass.getpass, token_fn=obtain_token, control_fn=get_control, status_fn=put_status,
                 run_fn=run_child, faces_dir=FACES_DIR, engine=None, client=None, max_steps=None,
                 state_file=background.STATE_FILE):
    def state(name, **extra):
        background.write_state(name, state_file, username=session.username, host=session.host,
                               model_load_sec=getattr(engine, 'load_sec', None), **extra)

    state('starting')
    if engine is None:
        engine, client = make_engine_and_client(session, args.source, out,
                                                on_loaded=lambda: state((background.read_state(state_file) or {}).get('state', 'idle')))

    def again():
        cfg = load_config(config_path)
        store.delete(cfg.get('host', session.host), cfg.get('username', session.username))
        if not interactive:
            out('[대기] 다시 로그인이 필요해요 — start_focus.bat 을 한 번 실행해 로그인해 주세요.')
            return None
        try:
            return relogin(cfg, config_path, store, input_fn, getpass_fn, token_fn, out)
        except (KeyboardInterrupt, EOFError):
            return None

    resident = Resident(session, engine, client, args.source, run_fn=run_fn, control_fn=control_fn,
                        status_fn=status_fn, faces_dir=faces_dir, out=out, on_unauthorized=again,
                        state_fn=state, stop_file=stop_file,
                        activity_fn=lambda: background.note_activity(state_file))
    state('idle')
    try:
        code = resident.run(max_steps)
    except KeyboardInterrupt:
        code = 0
    finally:
        if client is not None and hasattr(client, 'close'):
            client.close()
        final = background.read_state(state_file) or {}
        if final.get('state') != 'login_required':
            state('stopped')
        background.clear_stop(stop_file)
    out('Edge 실행기를 종료했습니다.')
    return code


def main(argv=None, input_fn=input, getpass_fn=getpass.getpass, token_fn=obtain_token, run_fn=run_child,
         config_path=CONFIG_PATH, faces_dir=FACES_DIR, out=print, check_modules=True, store=None,
         control_fn=get_control, status_fn=put_status, startup_folder=None, max_steps=None,
         state_file=background.STATE_FILE, stop_file=background.STOP_FILE, spawn_fn=background.spawn_background,
         alive=background.pid_alive, engine=None, client=None, sleep_fn=time.sleep):
    ap = argparse.ArgumentParser(description='Focus Edge 실행기 (상주 · 백그라운드)')
    ap.add_argument('--always-measure', action='store_true', help='앱 · 웹 버튼 없이 바로 측정 (REMOTE_CONTROL=0, 검증 실험용)')
    ap.add_argument('--log-frames', action='store_true', help='검증용 프레임 로그 CSV 기록 (LOG_FRAMES=1, 바로 실행)')
    ap.add_argument('--source', type=int, default=0, help='웹캠 번호 (기본 0)')
    ap.add_argument('--stop', action='store_true', help='백그라운드 실행기 끄기 (세션 저장 · 카메라 해제 후 종료)')
    ap.add_argument('--status', action='store_true', help='실행 중인지 · 대기/측정 상태 보기')
    ap.add_argument('--enroll', action='store_true', help='얼굴 다시 등록 (기존 샘플에 지금 조명의 샘플을 더함)')
    ap.add_argument('--logout', action='store_true', help='저장된 로그인(토큰) 삭제 (실행 중이면 끔)')
    ap.add_argument('--install-autostart', action='store_true', help='PC 를 켤 때 창 없이 자동 실행')
    ap.add_argument('--remove-autostart', action='store_true', help='자동 실행 해제')
    ap.add_argument('--foreground', action='store_true', help='이 창에서 실행 (문제 확인용, Ctrl+C 로 종료)')
    ap.add_argument('--background', action='store_true', help=argparse.SUPPRESS)  # 창 없는 실행기 본체
    ap.add_argument('--autostart', action='store_true', help=argparse.SUPPRESS)   # 예전 자동 실행 항목 호환
    args = ap.parse_args(argv)
    store = store if store is not None else TokenStore()

    if args.install_autostart:
        entry = autostart.install(LAUNCHER_PATH, background.pythonw_path(), startup_folder)
        if entry is None:
            out('시작프로그램 폴더를 찾을 수 없어요 (Windows 에서만 지원).')
            return 1
        out(f'PC 를 켤 때 Edge 실행기가 창 없이 자동으로 시작돼요.\n  등록 파일: {entry}\n'
            '  해제: start_focus.bat --remove-autostart · 상태: start_focus.bat --status\n'
            '먼저 start_focus.bat 을 한 번 실행해 로그인해 두면 다음부터는 비밀번호 없이 시작해요.')
        return 0
    if args.remove_autostart:
        out('자동 실행을 해제했어요.' if autostart.remove(startup_folder) else '등록된 자동 실행이 없어요.')
        return 0
    if args.status:
        data = background.running(state_file, alive)
        out(background.describe(data) if data else background.describe_stopped(background.read_state(state_file)))
        out(f"자동 실행: {'켜짐' if autostart.is_installed(startup_folder) else '꺼짐'} · 로그: {background.LOG_FILE}")
        return 0
    if args.stop:
        result = background.stop(state_file, stop_file, alive=alive, sleep=sleep_fn)
        out({'not_running': '실행 중인 실행기가 없어요.',
             'stopped': '실행기를 껐어요 (세션 저장 · 카메라 해제).',
             'killed': '응답이 없어 실행기를 강제로 껐어요. 못 보낸 기록은 다음 실행 때 보내요.'}[result])
        return 0
    if args.logout:
        if background.running(state_file, alive):
            background.stop(state_file, stop_file, alive=alive, sleep=sleep_fn)
            out('실행 중이던 실행기를 껐어요.')
        cfg = load_config(config_path)
        if cfg.get('host') and cfg.get('username') and store.delete(cfg['host'], cfg['username']):
            out(f"저장된 로그인을 지웠어요 ({cfg['username']} @ {cfg['host']}). 다음 실행 때 비밀번호를 물어요.")
        else:
            out('지울 저장된 로그인이 없어요.')
        return 0

    if args.background or args.autostart:
        return background_main(args, out, store, config_path, state_file, stop_file, alive, control_fn, status_fn,
                               run_fn, faces_dir, engine, client, max_steps)

    out('=== Focus Edge 실행기 ===\n')
    if check_modules and (missing := missing_modules()):
        out('필요한 패키지가 설치되지 않았습니다: ' + ', '.join(missing))
        out('Edge_System 폴더에서 실행: pip install -r requirements.txt')
        return 2

    if args.enroll:
        return enroll_main(args, out, input_fn, getpass_fn, token_fn, control_fn, store, config_path, run_fn,
                           faces_dir, state_file, alive)

    running_now = background.running(state_file, alive)
    if running_now and not (args.always_measure or args.log_frames):
        out(background.describe(running_now))
        out('이미 백그라운드에서 실행 중이에요. 끄려면 start_focus.bat --stop')
        return 0

    try:
        session = authenticate(config_path, store, input_fn, getpass_fn, token_fn, control_fn, out)
    except (KeyboardInterrupt, EOFError):
        out('\n취소했습니다.')
        return 1

    if args.always_measure or args.log_frames:
        return run_direct(session, args, input_fn, run_fn, faces_dir, out)
    if args.foreground:
        background.clear_stop(stop_file)
        if out is print:          # 이 창에서 실행해도 launcher.log 에 같이 남긴다 (예전엔 화면에만 → 12/4 22시 기록 없음)
            background.install_crash_logging(background.redirect_output(console=sys.__stdout__))
        return run_resident(session, args, out, store, config_path, stop_file, True, input_fn, getpass_fn,
                            token_fn, control_fn, status_fn, run_fn, faces_dir, engine, client, max_steps,
                            state_file)
    return start_background(session, out, state_file, stop_file, spawn_fn, alive, sleep_fn)


def start_background(session, out, state_file, stop_file, spawn_fn, alive, sleep_fn):
    """창 없는 실행기를 띄운다. 토큰은 그 프로세스의 환경변수로만 넘긴다 (keyring 이 없는 PC 에서도 동작)."""
    background.clear_stop(stop_file)
    env = dict(os.environ, BLOG_TOKEN=session.token, PYTHONIOENCODING='utf-8')
    env.pop('BLOG_PASS', None)
    proc = spawn_fn(LAUNCHER_PATH, env)
    deadline = time.monotonic() + START_WAIT_SEC
    while time.monotonic() < deadline:
        data = background.read_state(state_file)
        if data and data.get('pid') == getattr(proc, 'pid', None) and alive(data['pid']):
            break
        sleep_fn(0.3)
    out('백그라운드에서 실행을 시작했어요 — 이 창은 닫혀도 돼요.')
    out('  앱 또는 웹에서 [측정 시작]을 누르면 카메라가 켜지고, [측정 종료]를 누르면 꺼져요.')
    out(f'  상태: start_focus.bat --status · 끄기: start_focus.bat --stop · 로그: {background.LOG_FILE}')
    return 0


def background_main(args, out, store, config_path, state_file, stop_file, alive, control_fn, status_fn, run_fn,
                    faces_dir, engine, client, max_steps):
    """창 없는 실행기 본체 (pythonw). 입력을 기다리지 않는다 — 로그인이 없으면 상태를 남기고 끝난다."""
    if out is print:
        background.install_crash_logging(background.redirect_output())
    other = background.running(state_file, alive)
    if other and other.get('pid') != os.getpid():
        out(f"[실행기] 이미 실행 중이에요 (pid {other['pid']}) — 이 실행은 끝냅니다.")
        return 0
    background.clear_stop(stop_file)
    os.environ.setdefault('SHOW_PREVIEW', '0')           # 창 없이: 미리보기도 기본으로 끔 (SHOW_PREVIEW=1 로 켤 수 있음)
    session = session_without_prompt(config_path, store)
    if session is None:
        background.write_state('login_required', state_file)
        out('[실행기] 저장된 로그인이 없어요 — start_focus.bat 을 한 번 실행해 로그인해 주세요.')
        return 1
    out(f'[실행기] 백그라운드 시작: {session.username} @ {session.host} (pid {os.getpid()})')
    return run_resident(session, args, out, store, config_path, stop_file, False, control_fn=control_fn,
                        status_fn=status_fn, run_fn=run_fn, faces_dir=faces_dir, engine=engine, client=client,
                        max_steps=max_steps, state_file=state_file)


def enroll_main(args, out, input_fn, getpass_fn, token_fn, control_fn, store, config_path, run_fn, faces_dir,
                state_file, alive):
    """얼굴 다시 등록. 이미 등록돼 있으면 기존 샘플에 지금 조명의 샘플을 더한다 (여러 조명을 함께 학습)."""
    data = background.running(state_file, alive)
    if data and data.get('state') == 'measuring':
        out('지금 측정 중이라 카메라를 쓸 수 없어요. 앱 · 웹에서 측정을 끈 뒤 다시 실행해 주세요.')
        return 1
    cfg = load_config(config_path)
    username = cfg.get('username')
    if not username:
        try:
            username = authenticate(config_path, store, input_fn, getpass_fn, token_fn, control_fn, out).username
        except (KeyboardInterrupt, EOFError):
            out('\n취소했습니다.')
            return 1
    append = has_face(username, faces_dir)
    out(f'"{username}" 얼굴을 {"다시 " if append else ""}등록합니다 — ' + ENROLL_GUIDE)
    if append:
        out('기존 샘플은 그대로 두고 새 샘플을 더해요 (여러 조명을 함께 학습). 처음부터 다시 하려면 '
            'python enroll_face.py --name <아이디> 로 등록하세요.')
    code = run_fn(enroll_command(username, args.source, append=append), cwd=str(EDGE_DIR))
    if code == 0 and has_face(username, faces_dir):
        out('얼굴 등록 완료 — 실행 중인 실행기는 다음 측정부터 새 얼굴 모델을 써요.')
        return 0
    out('얼굴 등록이 끝나지 않았어요.')
    return 1


def run_direct(session, args, input_fn, run_fn, faces_dir, out):
    """검증 실험 경로 (예전과 같음): 얼굴 확인 뒤 detect.py 를 바로 실행 — 즉시 카메라를 켜고 측정."""
    try:
        if not ensure_face(session.username, args.source, input_fn, run_fn, faces_dir, out):
            out('얼굴이 등록되지 않아 종료합니다.')
            return 1
    except (KeyboardInterrupt, EOFError):
        out('\n취소했습니다.')
        return 1
    env = build_env(os.environ, session.host, session.username, session.token, args.always_measure, args.log_frames)
    out('-' * 50)
    if args.always_measure:
        out('측정을 바로 시작합니다 (--always-measure).')
    else:
        out('앱 또는 웹에서 [측정 시작]을 누르세요. 누르기 전까지는 측정 대기 상태입니다.')
    if args.log_frames:
        out('검증용 프레임 로그를 기록합니다 (Edge_System/logs).')
    out('종료하려면 이 창에서 Ctrl+C 를 누르세요.')
    out('-' * 50 + '\n')
    code = run_fn(detect_command(args.source), cwd=str(EDGE_DIR), env=env)
    out('\nEdge 를 종료했습니다.')
    return code


if __name__ == '__main__':
    sys.exit(main())
