"""Edge → 서버 REST 클라이언트 (E3).

- 서버가 꺼져 있거나 로그인에 실패해도 예외를 던지지 않고 경고만 출력한다 → 측정 · CSV 로그는 계속된다.
  연결 실패면 RETRY_LOGIN_SEC 뒤 다음 전송 때 다시 로그인을 시도하고, 계정 거부(400/401)면 다시 시도하지 않는다.
- 전송은 백그라운드 스레드 1개가 순서대로 처리한다 → 네트워크 지연이 프레임 루프를 막지 않는다.
- 세션 · 이벤트는 먼저 SQLite 오프라인 큐(offline_queue.py, E4)에 저장한 뒤 보낸다.
  실패하면 큐에 남겨 두고 지수 백오프로 자동 재전송, 프로그램을 다시 켜도 남은 것부터 보낸다.
  같은 세션(client_uuid)은 한 번만 쌓이고, 서버도 멱등이라 다시 보내도 중복 생성되지 않는다.
  서버가 내용을 거부(4xx, 401 · 408 · 429 제외)하면 다시 보내도 소용없으므로 경고 후 큐에서 뺀다.

- 인증: BLOG_TOKEN(서버 토큰, 상주 실행기가 자격 증명 관리자에서 꺼내 환경변수로만 넘김)이 있으면 그 토큰을 그대로 쓰고,
  없으면 예전처럼 BLOG_USER · BLOG_PASS 로 /api-token-auth/ 로그인. 토큰만 있는데 401 이면 다시 로그인할 수 없으므로
  경고 후 전송을 멈춘다 (세션 · 이벤트는 오프라인 큐에 남음 → 실행기로 다시 로그인하면 전송).

환경변수: BLOG_HOST(http://127.0.0.1:8000) · BLOG_TOKEN · BLOG_USER(admin) · BLOG_PASS(password) · API_TIMEOUT(5) · RETRY_LOGIN_SEC(30)
          UPLOAD_POSTS(0) — 1 일 때만 캡처 사진을 게시글로 올림 (기본은 사진 미전송, 사진은 큐에 넣지 않음)
          QUEUE_DB(Edge_System/queue.sqlite3) · RETRY_BASE_SEC(2) · RETRY_MAX_SEC(300) — 오프라인 큐
"""
import os
import queue
import threading
import time
from datetime import datetime

import requests

from offline_queue import OfflineQueue

OK, RETRY, DROP = 'ok', 'retry', 'drop'  # 전송 결과
RETRY_STATUS = {401, 408, 429}  # 4xx 중 다시 보내면 될 수 있는 것 (나머지 4xx 는 내용 거부)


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
    TICK_SEC = 1.0  # 전송 스레드가 큐 재전송 시각을 확인하는 주기

    def __init__(self, host=None, username=None, password=None, timeout=None, retry_login_sec=None,
                 background=True, login=True, queue_path=None, token=None):
        """queue_path: 오프라인 큐 SQLite 경로 (None → QUEUE_DB 또는 Edge_System/queue.sqlite3, 테스트는 ':memory:')."""
        self.host = (host or os.environ.get('BLOG_HOST', 'http://127.0.0.1:8000')).rstrip('/')
        self.username = username or os.environ.get('BLOG_USER', 'admin')
        self.password = password or os.environ.get('BLOG_PASS', 'password')
        self.timeout = float(timeout or os.environ.get('API_TIMEOUT', 5))
        self.retry_login_sec = float(retry_login_sec or os.environ.get('RETRY_LOGIN_SEC', 30))
        self.token = token or os.environ.get('BLOG_TOKEN') or None
        # 토큰만 받은 경우 (상주 실행기): 비밀번호가 없으므로 401 이면 다시 로그인하지 않는다
        self.token_only = bool(self.token) and not (password or os.environ.get('BLOG_PASS'))
        self._rejected = False          # 계정 거부 → 재시도 안 함
        self._failed_at = None          # 마지막 연결 실패 시각 (monotonic)
        self._queue = None
        self._closed = False
        self.outbox = OfflineQueue(queue_path)
        self._dirty = len(self.outbox) > 0   # 큐에 보낼 게 있을 수 있음
        if background:
            self._queue = queue.Queue()
            self._thread = threading.Thread(target=self._worker, name='api-client', daemon=True)
            self._thread.start()
            # atexit 에 맡기지 않는다: 종료 순서(세션 닫기 → 큐 저장 → 전송 시도 → 큐 닫기)는
            # 호출하는 쪽(presence.shutdown · 상주 실행기)이 정하고 마지막에 close() 를 직접 부른다
        if self.token:
            print(f'[API] 저장된 로그인(토큰)으로 인증: {self.username} @ {self.host}')
        elif login:
            self.login()
        if self._dirty:
            print(f'[API] 오프라인 큐에 미전송 {len(self.outbox)}건 → 재전송 시도')
            self.submit(self.flush)

    # ------------------------------------------------------------------ 로그인
    def login(self):
        if self.token_only:  # 비밀번호가 없어 다시 로그인할 수 없음
            self._rejected = True
            warn('저장된 로그인이 만료됨 (서버가 토큰 거부) → 전송 중지, 세션은 오프라인 큐에 보관. '
                 'start_focus.bat 을 다시 실행해 로그인하세요')
            return None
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
    def _send(self, method, path, what, **kwargs):
        """요청 1회 → (응답 또는 None, OK/RETRY/DROP, 실패 메시지)."""
        token = self.ensure_token()
        if not token:
            return None, RETRY, f'{what} 전송 건너뜀: 서버 미연결'
        headers = {'Authorization': 'Token ' + token, 'Accept': 'application/json'}
        try:
            res = requests.request(method, self.host + path, headers=headers, timeout=self.timeout, **kwargs)
        except requests.RequestException as e:
            return None, RETRY, f'{what} 전송 실패: {type(e).__name__}'
        if res.status_code == 401:
            self.token = None  # 토큰 무효 → 다음 전송 때 다시 로그인
        if res.status_code >= 400:
            outcome = RETRY if res.status_code in RETRY_STATUS or res.status_code >= 500 else DROP
            return None, outcome, f'{what} 전송 실패: HTTP {res.status_code} {res.text[:200]}'
        return res, OK, ''

    def request(self, method, path, what, quiet=False, **kwargs):
        """동기 요청 (큐 없이 1회). 실패하면 경고만 하고 None.
        quiet=True 면 실패 경고를 찍지 않는다 (5초 주기 폴링처럼 호출하는 쪽이 따로 알리는 경우)."""
        res, outcome, msg = self._send(method, path, what, **kwargs)
        if outcome != OK and not quiet:
            warn(msg)
        return res

    # ------------------------------------------------------------------ 오프라인 큐 (E4)
    def enqueue(self, key, method, path, what, body):
        """큐에 저장(같은 key 는 1번만)하고 전송 스레드에 보내기를 맡긴다."""
        if self._closed:          # 종료 순서가 어긋나도 닫힌 DB 는 건드리지 않는다 (12/3 ProgrammingError)
            self._late_put(key, method, path, what, body)
            return
        if self.outbox.put(key, method, path, what, body):
            self._dirty = True
        self.submit(self.flush)

    def _late_put(self, key, method, path, what, body):
        """close() 뒤에 들어온 항목: 새 연결로 큐 파일에만 저장 (다음 실행 때 전송). 메모리 큐면 저장할 곳이 없다."""
        if self.outbox.path == ':memory:':
            warn(f'{what}: 클라이언트가 이미 닫혀 저장하지 못함 (메모리 큐)')
            return
        late = OfflineQueue(self.outbox.path)
        try:
            late.put(key, method, path, what, body)
        finally:
            late.close()
        warn(f'{what}: 클라이언트가 닫힌 뒤 들어와 {self.outbox.path} 에 보관 → 다음 실행 때 전송')

    def flush(self, now=None, force=False):
        """큐 앞에서부터 순서대로 보낸다. 재전송 대기 시각 전이면 아무것도 안 함 (force=True 면 대기 무시). 보낸 건수를 돌려준다.
        네트워크 · 5xx 실패면 거기서 멈추고 백오프 (뒤 항목도 어차피 실패하고, 이벤트 → 세션 순서를 지키려고)."""
        if self._closed or not self._dirty:
            return 0
        now = time.monotonic() if now is None else now
        q = self.outbox
        if not force and not q.due(now):
            return 0
        retried = q.failures > 0
        if retried and not self.token and not self._rejected:
            self._failed_at = None  # 큐 백오프로 이미 기다렸으니 로그인 재시도 대기(30초)는 건너뛴다
        sent = 0
        while True:
            items = q.peek()
            if not items:
                break
            for it in items:
                _, outcome, msg = self._send(it['method'], it['path'], it['what'], json=it['body'])
                if outcome == OK:
                    q.remove(it['id'])
                    sent += 1
                elif outcome == DROP:
                    q.remove(it['id'])
                    warn(f'{msg} → 다시 보내도 안 되므로 큐에서 뺌')
                else:
                    q.note_attempt(it['id'], msg)
                    delay = q.failed(now)
                    warn(f'{msg} → 오프라인 큐 보관 {len(q)}건, {delay:g}초 뒤 재전송')
                    return sent
        self._dirty = False
        q.succeeded()
        if retried and sent:
            print(f'[API] 서버 연결 복구 → 오프라인 큐 {sent}건 재전송 완료')
        return sent

    def submit(self, fn, *args, **kwargs):
        if self._queue is None:
            return fn(*args, **kwargs)
        self._queue.put((fn, args, kwargs))

    def _worker(self):
        while True:
            try:
                item = self._queue.get(timeout=self.TICK_SEC)
            except queue.Empty:  # 할 일이 없을 때 → 재전송 시각이 됐으면 큐 비우기
                try:
                    self.flush()
                except Exception as e:
                    warn(f'재전송 중 예외: {type(e).__name__}: {e}')
                continue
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
        """종료 마지막 단계: 남은 항목을 한 번 더 보내 보고(재전송 대기 무시) 최대 timeout 초 기다린 뒤 스레드 종료 → 큐 닫기.
        못 보낸 세션 · 이벤트는 큐 파일에 남아 다음 실행 때 전송. 두 번 불러도 안전."""
        if self._closed:
            return
        worker_alive = False
        if self._queue is not None and self._thread.is_alive():
            if self._dirty:
                self.submit(self.flush, force=True)   # 종료 직전 전송 시도 (백오프 중이어도)
            deadline = time.monotonic() + timeout
            while self._queue.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(0.05)
            self._queue.put(None)
            self._thread.join(timeout=1.0)
            worker_alive = self._thread.is_alive()
        self._closed = True
        left = len(self.outbox)
        if left:
            where = '메모리 큐' if self.outbox.path == ':memory:' else self.outbox.path
            warn(f'미전송 {left}건은 {where} 에 보관 → 다음 실행 때 재전송')
        if not worker_alive:
            self.outbox.close()

    # ------------------------------------------------------------------ API
    def send_session(self, payload):
        """세션 결과 → 큐 (key = client_uuid, 같은 세션은 1건만)."""
        self.enqueue(f"session:{payload['client_uuid']}", 'POST', '/api/sessions/', '세션', payload)

    def send_event(self, type_, at_ts, session_uuid=None):
        payload = {'type': type_, 'at': iso(at_ts)}
        if session_uuid:
            payload['session_uuid'] = session_uuid
        self.enqueue(f"event:{session_uuid}:{type_}:{payload['at']}", 'POST', '/api/events/', f'이벤트({type_})',
                     payload)

    def send_post(self, title, text, image_path):
        """기존 블로그 게시글 (/api_root/Post/) + 캡처 이미지. 사진은 큐에 넣지 않는다 (실패하면 버림)."""
        self.submit(self._post_blog, title, text, image_path)

    def _post_blog(self, title, text, image_path):
        now = datetime.now().astimezone().isoformat()
        with open(image_path, 'rb') as f:
            res = self.request('POST', '/api_root/Post/', f'게시글({title})',
                               data={'title': title, 'text': text, 'created_date': now, 'published_date': now},
                               files={'image': f})
        if res is not None:
            print(f'[API] 게시글 등록: {title} -> {res.status_code}')
