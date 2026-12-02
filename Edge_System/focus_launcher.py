"""Focus Edge 실행기 — 상주 방식 (start_focus.bat 더블클릭 · PC 켤 때 자동 실행 → 이 파일).

평소 (상주)
  1. 로그인: Windows 자격 증명 관리자에 저장된 토큰으로 바로 시작. 없거나 서버가 거부하면(401) 서버 주소 · 아이디 · 비밀번호를
     묻고, 받은 토큰을 저장한다 (keyring 을 쓸 수 없으면 매번 비밀번호를 묻는다). 서버 주소 · 아이디만 launcher_config.json 에.
  2. 대기: 5초마다 GET /api/control/ 확인 + PUT /api/status/ (대시보드 · 앱에 '대기 중'). 카메라는 열지 않는다.
  3. 앱 · 웹에서 측정을 켜면 detect.py 실행 → 카메라 켜짐. 끄면 detect.py 가 진행 중 세션을 닫아 전송하고 스스로 종료 → 카메라 꺼짐.
     다시 2 로. (얼굴이 등록돼 있지 않으면 측정을 켤 때 등록부터)
검증 실험 (예전과 같음): --always-measure · --log-frames → 로그인 뒤 바로 detect.py 실행 (즉시 카메라 · 측정)

비밀번호는 저장하지 않고, 토큰은 OS 자격 증명 저장소와 detect.py 프로세스의 환경변수(BLOG_TOKEN)에만 있다
(저장소 폴더 · 설정 파일 · 로그 · 명령줄에 남지 않음).

사용: python focus_launcher.py [--always-measure] [--log-frames] [--source 0]
                               [--logout] [--install-autostart] [--remove-autostart]
"""
import argparse
import getpass
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import autostart
from credentials import TokenStore

EDGE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = EDGE_DIR / 'launcher_config.json'
FACES_DIR = EDGE_DIR / 'faces'  # enroll_face.py 가 저장하고 presence.py 가 읽는 곳
BAT_PATH = EDGE_DIR / 'start_focus.bat'
DEFAULT_HOST = 'https://pyr.pythonanywhere.com'
CONFIG_KEYS = ('host', 'username')  # 파일에 저장하는 값은 이 둘뿐 (비밀번호 · 토큰 저장 안 함)
REQUIRED_MODULES = {'requests': 'requests', 'cv2': 'opencv-contrib-python', 'torch': 'torch'}
POLL_SEC = 5.0                      # 대기 중 제어값 확인 간격 (detect.py 의 CONTROL_POLL_SEC 와 같게)
QUICK_EXIT_SEC = 20                 # detect.py 가 이보다 빨리 오류로 끝나면 잠시 쉬었다 다시 (무한 재시작 방지)
RETRY_AFTER_CRASH_SEC = 30
STOP_WAIT_SEC = 30                  # 실행기를 끌 때 detect.py 가 세션 · 큐를 정리하도록 기다리는 최대 시간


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
    """GET /api/control/ → (enabled 또는 None, OK | UNAUTHORIZED | OFFLINE)."""
    import requests
    try:
        res = requests.get(host + '/api/control/', headers={'Authorization': f'Token {token}',
                                                             'Accept': 'application/json'}, timeout=timeout)
    except requests.RequestException:
        return None, OFFLINE
    if res.status_code in (401, 403):
        return None, UNAUTHORIZED
    if res.status_code != 200:
        return None, OFFLINE
    try:
        value = res.json().get('enabled')
    except (ValueError, AttributeError):
        return None, OFFLINE
    return (value, OK) if isinstance(value, bool) else (None, OFFLINE)


def idle_status():
    """대기 중 PUT /api/status/ 본문 — presence.idle_status(measuring=False) 와 같은 값 (영상 · 사진 없음)."""
    return {'state': 'IDLE', 'measuring': False, 'session_started_at': None,
            'present_sec': 0.0, 'distracted_sec': 0.0, 'focus_sec': 0.0}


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


# ---------------------------------------------------------------- detect.py 실행 준비
def build_env(base_env, host, username, token, always_measure=False, log_frames=False, resident=False,
              stop_file=None, launch_ts=None):
    """detect.py 에 넘길 환경변수. 인증은 토큰(BLOG_TOKEN)만 — 비밀번호는 넘기지 않는다.
    resident=True: 측정이 꺼지면 detect.py 가 세션을 닫고 스스로 끝나게 (FOCUS_EXIT_WHEN_DISABLED)."""
    env = dict(base_env)
    env.pop('BLOG_PASS', None)
    env.update(BLOG_HOST=host, BLOG_USER=username, BLOG_TOKEN=token,
               REMOTE_CONTROL='0' if always_measure else '1', PYTHONIOENCODING='utf-8')
    if log_frames:
        env['LOG_FRAMES'] = '1'
    for key in ('FOCUS_EXIT_WHEN_DISABLED', 'FOCUS_STOP_FILE', 'FOCUS_LAUNCH_TS'):
        env.pop(key, None)
    if resident:
        env['FOCUS_EXIT_WHEN_DISABLED'] = '1'
        if stop_file:
            env['FOCUS_STOP_FILE'] = str(stop_file)
        if launch_ts:
            env['FOCUS_LAUNCH_TS'] = f'{launch_ts:.3f}'
    return env


def detect_command(source=0, python=sys.executable):
    return [python, str(EDGE_DIR / 'detect.py'), '--weights', str(EDGE_DIR / 'yolov5s.pt'), '--source', str(source)]


def enroll_command(username, source=0, python=sys.executable):
    return [python, str(EDGE_DIR / 'enroll_face.py'), '--name', username, '--source', str(source)]


def run_child(cmd, cwd=None, env=None, stop_file=None):
    """자식 프로세스 실행 → 종료 코드. Ctrl+C 는 같은 창의 자식도 받으므로, 자식이 남은 기록을
    정리하고 끝날 때까지 기다린다. stop_file 이 있으면 먼저 그 파일을 만들어 스스로 끝나게 하고(Windows 에서 신호 없이 안전),
    STOP_WAIT_SEC 안에 안 끝나면 그때만 강제 종료 (그래도 못 보낸 세션 · 이벤트는 오프라인 큐 파일에 남아 있다)."""
    proc = subprocess.Popen(cmd, cwd=cwd, env=env)
    interrupted = False
    while True:
        try:
            code = proc.wait()
            break
        except KeyboardInterrupt:
            interrupted = True
            print('\n종료하는 중입니다. 남은 기록을 정리하고 있어요...')
            if stop_file:
                Path(stop_file).touch()
            try:
                code = proc.wait(timeout=STOP_WAIT_SEC)
                break
            except subprocess.TimeoutExpired:
                proc.kill()
                code = proc.wait()
                break
            except KeyboardInterrupt:
                continue
    if interrupted and stop_file:  # 상주 모드: 자식 정리가 끝난 뒤 실행기도 끝낸다 (대기로 돌아가지 않음)
        raise KeyboardInterrupt
    return code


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


def authenticate(config_path, store, input_fn=input, getpass_fn=getpass.getpass, token_fn=obtain_token,
                 control_fn=get_control, out=print):
    """저장된 토큰이 있으면 그걸로 (서버가 거부하면 지우고 다시 로그인), 없으면 비밀번호로 로그인 → Session."""
    cfg = load_config(config_path)
    host, username = cfg.get('host'), cfg.get('username')
    if host and username and store.available:
        token = store.get(host, username)
        if token:
            _, status = control_fn(host, token)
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


def ensure_face(username, source, input_fn=input, run_fn=run_child, faces_dir=FACES_DIR, out=print, ask_retry=True):
    """얼굴 모델이 없으면 등록. 등록됐으면 True, 사용자가 그만두면(또는 ask_retry=False 이고 실패하면) False."""
    while not has_face(username, faces_dir):
        out(f'"{username}" 으로 등록된 얼굴이 없습니다. 얼굴을 등록합니다.')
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
    """대기 ↔ 측정 전환. 네트워크 · 프로세스 · 시간 함수를 주입받아 단위 테스트할 수 있다."""

    def __init__(self, session, source=0, run_fn=run_child, control_fn=get_control, status_fn=put_status,
                 sleep_fn=time.sleep, clock=time.monotonic, wall=time.time, faces_dir=FACES_DIR, out=print,
                 on_unauthorized=None, base_env=None, poll_sec=POLL_SEC):
        self.s, self.source = session, source
        self.run_fn, self.control_fn, self.status_fn = run_fn, control_fn, status_fn
        self.sleep, self.clock, self.wall = sleep_fn, clock, wall
        self.faces_dir, self.out = faces_dir, out
        self.on_unauthorized = on_unauthorized          # () -> Session (다시 로그인) 또는 None (그만)
        self.base_env = os.environ if base_env is None else base_env
        self.poll_sec = poll_sec
        self.offline = False
        self.face_failed = False                        # 얼굴 등록 실패 → 측정이 꺼졌다 다시 켜질 때까지 재시도 안 함
        self.runs = 0

    def intro(self):
        self.out('-' * 56)
        self.out('대기 중 — 카메라는 꺼져 있어요. 앱 또는 웹에서 [측정 시작]을 누르면 켜져요.')
        self.out(f'측정을 켜면 최대 {self.poll_sec:g}초 안에 알아채고, 카메라 · 모델을 여는 데 10~30초쯤 걸려요.')
        self.out('측정을 끄면 진행 중 세션을 저장하고 카메라를 꺼요. 실행기를 끝내려면 이 창에서 Ctrl+C')
        self.out('-' * 56 + '\n')

    def step(self):
        """제어값 1번 확인 → 'idle' | 'measured' | 'offline' | 'relogin' | 'stop'."""
        enabled, status = self.control_fn(self.s.host, self.s.token)
        if status == UNAUTHORIZED:
            return self.handle_unauthorized()
        if status == OFFLINE:
            if not self.offline:
                self.out('[대기] 서버에 연결할 수 없어요 → 다시 시도하는 중 (카메라는 꺼진 채로)')
            self.offline = True
            self.sleep(self.poll_sec)
            return 'offline'
        if self.offline:
            self.out('[대기] 서버 연결 복구')
            self.offline = False
        if not enabled:
            self.face_failed = False
            if self.status_fn(self.s.host, self.s.token, idle_status()) == UNAUTHORIZED:
                return self.handle_unauthorized()
            self.sleep(self.poll_sec)
            return 'idle'
        if self.face_failed:
            self.sleep(self.poll_sec)
            return 'idle'
        return self.measure()

    def measure(self):
        if not has_face(self.s.username, self.faces_dir):
            self.out('[측정] 얼굴이 등록돼 있지 않아 먼저 얼굴을 등록합니다.')
            if not ensure_face(self.s.username, self.source, run_fn=self.run_fn, faces_dir=self.faces_dir,
                               out=self.out, ask_retry=False):
                self.out('[측정] 얼굴 등록이 끝나지 않았어요. 앱 · 웹에서 측정을 껐다가 다시 켜면 다시 등록해요.')
                self.face_failed = True
                return 'idle'
        launch = self.wall()
        self.status_fn(self.s.host, self.s.token, idle_status())   # 아직 측정 전 → 앱 · 웹은 '카메라 켜는 중'
        self.out('[측정] 측정 시작을 감지했어요 → 카메라를 켜는 중 (10~30초)')
        stop_file = Path(tempfile.gettempdir()) / f'focus-edge-stop-{os.getpid()}-{self.runs}'
        stop_file.unlink(missing_ok=True)
        env = build_env(self.base_env, self.s.host, self.s.username, self.s.token, resident=True,
                        stop_file=stop_file, launch_ts=launch)
        started = self.clock()
        code = self.run_fn(detect_command(self.source), cwd=str(EDGE_DIR), env=env, stop_file=stop_file)
        stop_file.unlink(missing_ok=True)
        self.runs += 1
        took = self.clock() - started
        if code not in (0, None) and took < QUICK_EXIT_SEC:
            self.out(f'[측정] Edge 가 바로 종료됐어요 (코드 {code}). {RETRY_AFTER_CRASH_SEC}초 뒤 다시 시도해요 — '
                     '카메라를 다른 프로그램이 쓰고 있지 않은지 확인하세요.')
            self.sleep(RETRY_AFTER_CRASH_SEC)
        else:
            self.out('[대기] 측정이 끝나 카메라를 껐어요. 다시 대기 중이에요.\n')
        return 'measured'

    def handle_unauthorized(self):
        self.out('[대기] 서버가 저장된 로그인을 거부했어요 (만료). 다시 로그인해 주세요.')
        new = self.on_unauthorized() if self.on_unauthorized else None
        if new is None:
            return 'stop'
        self.s = new
        return 'relogin'

    def run(self, max_steps=None):
        self.intro()
        steps = 0
        while max_steps is None or steps < max_steps:
            if self.step() == 'stop':
                return 1
            steps += 1
        return 0


# ---------------------------------------------------------------- main
def main(argv=None, input_fn=input, getpass_fn=getpass.getpass, token_fn=obtain_token, run_fn=run_child,
         config_path=CONFIG_PATH, faces_dir=FACES_DIR, out=print, check_modules=True, store=None,
         control_fn=get_control, status_fn=put_status, sleep_fn=time.sleep, startup_folder=None, max_steps=None):
    ap = argparse.ArgumentParser(description='Focus Edge 실행기 (상주)')
    ap.add_argument('--always-measure', action='store_true', help='앱 · 웹 버튼 없이 바로 측정 (REMOTE_CONTROL=0, 검증 실험용)')
    ap.add_argument('--log-frames', action='store_true', help='검증용 프레임 로그 CSV 기록 (LOG_FRAMES=1, 바로 실행)')
    ap.add_argument('--source', type=int, default=0, help='웹캠 번호 (기본 0)')
    ap.add_argument('--logout', action='store_true', help='저장된 로그인(토큰) 삭제')
    ap.add_argument('--install-autostart', action='store_true', help='PC 를 켤 때 자동 실행 (시작프로그램, 최소화)')
    ap.add_argument('--remove-autostart', action='store_true', help='자동 실행 해제')
    ap.add_argument('--autostart', action='store_true', help=argparse.SUPPRESS)  # 시작프로그램에서 실행할 때
    args = ap.parse_args(argv)
    store = store if store is not None else TokenStore()

    if args.install_autostart:
        entry = autostart.install(BAT_PATH, startup_folder)
        if entry is None:
            out('시작프로그램 폴더를 찾을 수 없어요 (Windows 에서만 지원).')
            return 1
        out(f'PC 를 켤 때 Edge 실행기가 최소화된 창으로 자동 실행돼요.\n  등록 파일: {entry}\n'
            '  해제: start_focus.bat --remove-autostart\n'
            '먼저 start_focus.bat 을 한 번 실행해 로그인해 두면 다음부터는 비밀번호 없이 시작해요.')
        return 0
    if args.remove_autostart:
        out('자동 실행을 해제했어요.' if autostart.remove(startup_folder) else '등록된 자동 실행이 없어요.')
        return 0
    if args.logout:
        cfg = load_config(config_path)
        if cfg.get('host') and cfg.get('username') and store.delete(cfg['host'], cfg['username']):
            out(f"저장된 로그인을 지웠어요 ({cfg['username']} @ {cfg['host']}). 다음 실행 때 비밀번호를 물어요.")
        else:
            out('지울 저장된 로그인이 없어요.')
        return 0

    out('=== Focus Edge 실행기 ===\n')
    if check_modules and (missing := missing_modules()):
        out('필요한 패키지가 설치되지 않았습니다: ' + ', '.join(missing))
        out('Edge_System 폴더에서 실행: pip install -r requirements.txt')
        return 2

    try:
        session = authenticate(config_path, store, input_fn, getpass_fn, token_fn, control_fn, out)
    except (KeyboardInterrupt, EOFError):
        out('\n취소했습니다.')
        return 1

    if args.always_measure or args.log_frames:
        return run_direct(session, args, input_fn, run_fn, faces_dir, out)

    def again():
        cfg = load_config(config_path)
        store.delete(cfg.get('host', session.host), cfg.get('username', session.username))
        try:
            return relogin(cfg, config_path, store, input_fn, getpass_fn, token_fn, out)
        except (KeyboardInterrupt, EOFError):
            return None

    resident = Resident(session, args.source, run_fn=run_fn, control_fn=control_fn, status_fn=status_fn,
                        sleep_fn=sleep_fn, faces_dir=faces_dir, out=out, on_unauthorized=again)
    try:
        code = resident.run(max_steps)
    except KeyboardInterrupt:
        code = 0
    out('\nEdge 실행기를 종료했습니다.')
    return code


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
