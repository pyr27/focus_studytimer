"""Edge → 서버 REST 클라이언트 (E3).

- 서버가 꺼져 있거나 로그인에 실패해도 예외를 던지지 않고 경고만 출력한다 → 측정 · CSV 로그는 계속된다.
  연결 실패면 RETRY_LOGIN_SEC 뒤 다음 전송 때 다시 로그인을 시도하고, 계정 거부(400/401)면 다시 시도하지 않는다.
- 전송은 백그라운드 스레드 1개가 순서대로 처리한다 → 네트워크 지연이 프레임 루프를 막지 않는다.
- 실패한 전송은 경고 후 버린다 (재전송 · 오프라인 큐는 #16 E4).

환경변수: BLOG_HOST(http://127.0.0.1:8000) · BLOG_USER(admin) · BLOG_PASS(password) · API_TIMEOUT(5) · RETRY_LOGIN_SEC(30)
          UPLOAD_POSTS(0) — 1 일 때만 캡처 사진을 게시글로 올림 (기본은 사진 미전송)
"""
import atexit
import os
import queue
import threading
import time
from datetime import datetime

import requests


def iso(ts):
    """time.time() → 로컬 시간대 포함 ISO 8601 (서버 DateTimeField 용)."""
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec='milliseconds')


def warn(msg):
    print(f'[API] 경고: {msg}')


def upload_posts_enabled():
    """사진 게시글(/api_root/Post/) 업로드 여부. 공통평가 02 기능이라 기본 꺼짐, UPLOAD_POSTS=1 일 때만 켬.
    세션 · 이벤트 전송(/api/sessions/, /api/events/)과는 무관하다."""
    return os.environ.get('UPLOAD_POSTS', '0') == '1'


class ApiClient:
    def __init__(self, host=None, username=None, password=None, timeout=None, retry_login_sec=None,
                 background=True, login=True):
        self.host = (host or os.environ.get('BLOG_HOST', 'http://127.0.0.1:8000')).rstrip('/')
        self.username = username or os.environ.get('BLOG_USER', 'admin')
        self.password = password or os.environ.get('BLOG_PASS', 'password')
        self.timeout = float(timeout or os.environ.get('API_TIMEOUT', 5))
        self.retry_login_sec = float(retry_login_sec or os.environ.get('RETRY_LOGIN_SEC', 30))
        self.token = None
        self._rejected = False          # 계정 거부 → 재시도 안 함
        self._failed_at = None          # 마지막 연결 실패 시각 (monotonic)
        self._queue = None
        if background:
            self._queue = queue.Queue()
            self._thread = threading.Thread(target=self._worker, name='api-client', daemon=True)
            self._thread.start()
            atexit.register(self.close)
        if login:
            self.login()

    # ------------------------------------------------------------------ 로그인
    def login(self):
        try:
            res = requests.post(self.host + '/api-token-auth/',
                                data={'username': self.username, 'password': self.password}, timeout=self.timeout)
        except requests.RequestException as e:
            self._failed_at = time.monotonic()
            warn(f'서버 연결 실패 ({self.host}, {type(e).__name__}) → 서버 전송 없이 측정 계속, '
                 f'{self.retry_login_sec:g}초 뒤 다시 시도')
            return None
        if res.status_code != 200:
            self._rejected = res.status_code in (400, 401, 403)
            if not self._rejected:
                self._failed_at = time.monotonic()
            warn(f'로그인 실패 HTTP {res.status_code} (BLOG_USER={self.username}, BLOG_PASS 확인) → 서버 전송 없이 측정 계속')
            return None
        try:
            self.token = res.json()['token']
        except (ValueError, KeyError, TypeError):
            self._failed_at = time.monotonic()
            warn('로그인 응답에 token 이 없음 → 서버 전송 없이 측정 계속')
            return None
        self._failed_at = None
        print(f'[API] 로그인 성공: {self.username} @ {self.host}')
        return self.token

    def ensure_token(self):
        if self.token or self._rejected:
            return self.token
        if self._failed_at is not None and time.monotonic() - self._failed_at < self.retry_login_sec:
            return None
        return self.login()

    # ------------------------------------------------------------------ 요청
    def request(self, method, path, what, quiet=False, **kwargs):
        """동기 요청. 실패하면 경고만 하고 None. (보통은 send_* 로 백그라운드 전송)
        quiet=True 면 실패 경고를 찍지 않는다 (5초 주기 폴링처럼 호출하는 쪽이 따로 알리는 경우)."""
        say = (lambda m: None) if quiet else warn
        token = self.ensure_token()
        if not token:
            say(f'{what} 전송 건너뜀: 서버 미연결 (재전송은 #16)')
            return None
        headers = {'Authorization': 'Token ' + token, 'Accept': 'application/json'}
        try:
            res = requests.request(method, self.host + path, headers=headers, timeout=self.timeout, **kwargs)
        except requests.RequestException as e:
            say(f'{what} 전송 실패: {type(e).__name__} (재전송은 #16)')
            return None
        if res.status_code == 401:
            self.token = None  # 토큰 무효 → 다음 전송 때 다시 로그인
        if res.status_code >= 400:
            say(f'{what} 전송 실패: HTTP {res.status_code} {res.text[:200]}')
            return None
        return res

    def submit(self, fn, *args, **kwargs):
        if self._queue is None:
            return fn(*args, **kwargs)
        self._queue.put((fn, args, kwargs))

    def _worker(self):
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                fn, args, kwargs = item
                fn(*args, **kwargs)
            except Exception as e:  # 전송 스레드는 절대 죽지 않게
                warn(f'전송 중 예외: {type(e).__name__}: {e}')
            finally:
                self._queue.task_done()

    def close(self, timeout=5.0):
        """남은 전송을 최대 timeout 초 기다린 뒤 스레드 종료."""
        if self._queue is None or not self._thread.is_alive():
            return
        deadline = time.monotonic() + timeout
        while self._queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)
        if self._queue.unfinished_tasks:
            warn(f'종료 시 미전송 {self._queue.unfinished_tasks}건 버림 (재전송은 #16)')
        self._queue.put(None)
        self._thread.join(timeout=1.0)

    # ------------------------------------------------------------------ API
    def send_session(self, payload):
        self.submit(self.request, 'POST', '/api/sessions/', '세션', json=payload)

    def send_event(self, type_, at_ts, session_uuid=None):
        payload = {'type': type_, 'at': iso(at_ts)}
        if session_uuid:
            payload['session_uuid'] = session_uuid
        self.submit(self.request, 'POST', '/api/events/', f'이벤트({type_})', json=payload)

    def send_post(self, title, text, image_path):
        """기존 블로그 게시글 (/api_root/Post/) + 캡처 이미지."""
        self.submit(self._post_blog, title, text, image_path)

    def _post_blog(self, title, text, image_path):
        now = datetime.now().astimezone().isoformat()
        with open(image_path, 'rb') as f:
            res = self.request('POST', '/api_root/Post/', f'게시글({title})',
                               data={'title': title, 'text': text, 'created_date': now, 'published_date': now},
                               files={'image': f})
        if res is not None:
            print(f'[API] 게시글 등록: {title} -> {res.status_code}')
