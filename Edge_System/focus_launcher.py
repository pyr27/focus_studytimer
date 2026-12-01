"""Focus Edge 실행기 — 터미널 명령 없이 Edge 를 켠다 (start_focus.bat 더블클릭 → 이 파일).

순서
  1. 서버 주소 · 아이디 입력 (launcher_config.json 에 저장, 다음부터 기본값 → 엔터만 치면 그대로)
  2. 비밀번호 입력 (화면에 표시하지 않고 파일에도 저장하지 않음, 매번 입력)
  3. 로그인 확인 → 실패하면 이유를 안내하고 다시 입력
  4. 그 아이디의 얼굴 모델(faces/<아이디>.yml)이 없으면 enroll_face.py 로 등록
  5. 환경변수(BLOG_HOST · BLOG_USER · BLOG_PASS …)를 넣어 detect.py 를 웹캠으로 실행 (측정 대기 상태로 시작)

비밀번호는 detect.py 프로세스의 환경변수로만 넘긴다 (파일 · 화면 · 로그에 남기지 않음).
기존 방식(환경변수 + python detect.py)은 그대로 쓸 수 있다.

사용: python focus_launcher.py [--always-measure] [--log-frames] [--source 0]
  --always-measure : 앱 · 웹 버튼 없이 바로 측정 (REMOTE_CONTROL=0, 검증 실험용)
  --log-frames     : 검증용 프레임 로그 CSV 기록 (LOG_FRAMES=1)
"""
import argparse
import getpass
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

EDGE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = EDGE_DIR / 'launcher_config.json'
FACES_DIR = EDGE_DIR / 'faces'  # enroll_face.py 가 저장하고 presence.py 가 읽는 곳
DEFAULT_HOST = 'https://pyr.pythonanywhere.com'
CONFIG_KEYS = ('host', 'username')  # 파일에 저장하는 값은 이 둘뿐 (비밀번호 · 토큰 저장 안 함)
REQUIRED_MODULES = {'requests': 'requests', 'cv2': 'opencv-contrib-python', 'torch': 'torch'}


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
    """host · username 만 저장한다 (다른 키가 들어와도 버림 → 비밀번호가 실수로 저장되지 않음)."""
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


# ---------------------------------------------------------------- 로그인 확인
def check_login(host, username, password, timeout=10):
    """POST /api-token-auth/ → (성공 여부, 실패 이유 한국어)."""
    import requests
    try:
        res = requests.post(host + '/api-token-auth/', data={'username': username, 'password': password},
                            timeout=timeout)
    except requests.exceptions.Timeout:
        return False, f'서버 응답이 너무 늦습니다 ({host}). 잠시 후 다시 시도하세요.'
    except requests.exceptions.InvalidURL:
        return False, f'서버 주소 형식이 올바르지 않습니다: {host}'
    except requests.RequestException:
        return False, f'서버에 연결할 수 없습니다 ({host}). 서버 주소와 인터넷 연결을 확인하세요.'
    if res.status_code in (400, 401):
        return False, '아이디 또는 비밀번호가 올바르지 않습니다. (가입 직후라면 관리자 승인 전일 수 있습니다)'
    if res.status_code in (404, 405):
        return False, f'로그인 주소를 찾을 수 없습니다. 서버 주소가 맞는지 확인하세요 ({host}).'
    if res.status_code >= 500:
        return False, f'서버 오류입니다 (HTTP {res.status_code}). 잠시 후 다시 시도하세요.'
    if res.status_code != 200:
        return False, f'로그인에 실패했습니다 (HTTP {res.status_code}).'
    try:
        ok = bool(res.json().get('token'))
    except (ValueError, AttributeError):
        ok = False
    if not ok:
        return False, f'Focus 서버의 응답이 아닙니다. 서버 주소를 확인하세요 ({host}).'
    return True, ''


# ---------------------------------------------------------------- detect.py 실행 준비
def build_env(base_env, host, username, password, always_measure=False, log_frames=False):
    """detect.py 에 넘길 환경변수. 기본은 측정 대기(REMOTE_CONTROL=1) → 앱 · 웹의 측정 시작 버튼으로 시작."""
    env = dict(base_env)
    env.update(BLOG_HOST=host, BLOG_USER=username, BLOG_PASS=password,
               REMOTE_CONTROL='0' if always_measure else '1', PYTHONIOENCODING='utf-8')
    if log_frames:
        env['LOG_FRAMES'] = '1'
    return env


def detect_command(source=0, python=sys.executable):
    return [python, str(EDGE_DIR / 'detect.py'), '--weights', str(EDGE_DIR / 'yolov5s.pt'), '--source', str(source)]


def enroll_command(username, source=0, python=sys.executable):
    return [python, str(EDGE_DIR / 'enroll_face.py'), '--name', username, '--source', str(source)]


def run_child(cmd, cwd=None, env=None):
    """자식 프로세스 실행 → 종료 코드. Ctrl+C 는 같은 창의 자식도 받으므로, 자식이 남은 기록을
    정리하고 끝날 때까지 기다린다 (바로 죽이면 마지막 세션이 오프라인 큐에 못 들어갈 수 있음)."""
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


# ---------------------------------------------------------------- 대화 흐름
def ask(input_fn, label, default=''):
    shown = f'{label} [{default}]: ' if default else f'{label}: '
    return input_fn(shown).strip() or default


def login_loop(cfg, input_fn=input, getpass_fn=getpass.getpass, login_fn=check_login, out=print):
    """로그인에 성공할 때까지 묻는다 → (host, username, password)."""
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
        ok, reason = login_fn(host, username, password)
        if ok:
            out(f'로그인 성공: {username} @ {host}\n')
            return host, username, password
        out(f'로그인 실패: {reason}\n다시 입력하세요. (그만두려면 Ctrl+C)\n')


def ensure_face(username, source, input_fn=input, run_fn=run_child, faces_dir=FACES_DIR, out=print):
    """얼굴 모델이 없으면 등록. 등록됐으면 True, 사용자가 그만두면 False."""
    while not has_face(username, faces_dir):
        out(f'"{username}" 으로 등록된 얼굴이 없습니다. 얼굴을 등록합니다.')
        out('카메라 창이 뜨면 정면을 보고 고개를 천천히 조금씩 돌려 주세요. (s: 바로 저장, q: 취소)\n')
        run_fn(enroll_command(username, source), cwd=str(EDGE_DIR))
        if has_face(username, faces_dir):
            out('얼굴 등록 완료.\n')
            break
        again = ask(input_fn, '얼굴 등록에 실패했습니다. 다시 시도할까요? (Y/n)', 'y')
        if again.lower() not in ('y', 'yes', 'ㅛ'):
            return False
    return True


def main(argv=None, input_fn=input, getpass_fn=getpass.getpass, login_fn=check_login, run_fn=run_child,
         config_path=CONFIG_PATH, faces_dir=FACES_DIR, out=print, check_modules=True):
    ap = argparse.ArgumentParser(description='Focus Edge 실행기')
    ap.add_argument('--always-measure', action='store_true', help='앱 · 웹 버튼 없이 바로 측정 (REMOTE_CONTROL=0)')
    ap.add_argument('--log-frames', action='store_true', help='검증용 프레임 로그 CSV 기록 (LOG_FRAMES=1)')
    ap.add_argument('--source', type=int, default=0, help='웹캠 번호 (기본 0)')
    args = ap.parse_args(argv)

    out('=== Focus Edge 실행기 ===\n')
    if check_modules and (missing := missing_modules()):
        out('필요한 패키지가 설치되지 않았습니다: ' + ', '.join(missing))
        out('Edge_System 폴더에서 실행: pip install -r requirements.txt')
        return 2

    try:
        host, username, password = login_loop(load_config(config_path), input_fn, getpass_fn, login_fn, out)
        save_config({'host': host, 'username': username}, config_path)
        if not ensure_face(username, args.source, input_fn, run_fn, faces_dir, out):
            out('얼굴이 등록되지 않아 종료합니다.')
            return 1
    except (KeyboardInterrupt, EOFError):
        out('\n취소했습니다.')
        return 1

    env = build_env(os.environ, host, username, password, args.always_measure, args.log_frames)
    del password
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
