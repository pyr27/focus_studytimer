"""E4 오프라인 큐 — 서버로 보낼 세션 · 이벤트를 SQLite 에 먼저 저장하고, 보내지면 지운다.

- 전송 실패(서버 꺼짐 · 네트워크 · 5xx)면 큐에 남겨 두고 지수 백오프(2 → 4 → 8 … 최대 300초)로 다시 보낸다.
- 파일(Edge_System/queue.sqlite3)에 남으므로 프로그램을 껐다 켜도 다음 실행 때 이어서 보낸다.
- key(세션은 client_uuid) 가 같은 항목은 한 번만 쌓인다 → 같은 세션을 여러 번 넣어도 1건만 전송.
  서버도 같은 client_uuid 를 기존 건으로 돌려주므로(멱등), 응답을 못 받고 다시 보내도 중복 생성되지 않는다.
- 여기에는 시간 · 상태 값만 들어간다 (얼굴 영상 · 사진 없음).

cv2 · requests 를 쓰지 않아 단위 테스트에서 바로 쓸 수 있다.
환경변수: QUEUE_DB(Edge_System/queue.sqlite3) · RETRY_BASE_SEC(2) · RETRY_MAX_SEC(300)
"""
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

EDGE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = EDGE_DIR / 'queue.sqlite3'

SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    key        TEXT    NOT NULL UNIQUE,
    method     TEXT    NOT NULL,
    path       TEXT    NOT NULL,
    what       TEXT    NOT NULL,
    body       TEXT    NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at REAL    NOT NULL
)
"""


def default_db_path():
    return os.environ.get('QUEUE_DB') or str(DEFAULT_DB)


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def backoff_delay(failures, base=2.0, cap=300.0):
    """연속 실패 n 회 뒤 다음 시도까지 기다릴 초: base · 2^(n-1), 최대 cap. (n=0 → 0)"""
    if failures <= 0:
        return 0.0
    return min(cap, base * (2 ** (failures - 1)))


class OfflineQueue:
    """FIFO 전송 대기열. 여러 스레드(프레임 루프의 put, 전송 스레드의 peek/remove)에서 써도 되게 잠금을 건다."""

    def __init__(self, path=None, base=None, cap=None):
        self.path = str(path or default_db_path())
        if self.path != ':memory:':
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.base = base if base is not None else _env_float('RETRY_BASE_SEC', 2)
        self.cap = cap if cap is not None else _env_float('RETRY_MAX_SEC', 300)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=5)
        with self._lock, self._db:
            self._db.execute(SCHEMA)
        # 백오프 상태는 메모리에만 (재실행하면 바로 한 번 시도)
        self.failures = 0
        self.next_try = 0.0

    # ------------------------------------------------------------------ 저장 · 조회
    def put(self, key, method, path, what, body):
        """새 항목이면 True, 같은 key 가 이미 있으면 False (중복 적재 안 함)."""
        with self._lock, self._db:
            cur = self._db.execute(
                'INSERT OR IGNORE INTO outbox (key, method, path, what, body, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (key, method, path, what, json.dumps(body, ensure_ascii=False), time.time()))
            return cur.rowcount == 1

    def peek(self, limit=50):
        """앞에서부터 limit 개: [{id, key, method, path, what, body, attempts}]"""
        with self._lock:
            rows = self._db.execute(
                'SELECT id, key, method, path, what, body, attempts FROM outbox ORDER BY id LIMIT ?', (limit,)).fetchall()
        return [{'id': r[0], 'key': r[1], 'method': r[2], 'path': r[3], 'what': r[4], 'body': json.loads(r[5]),
                 'attempts': r[6]} for r in rows]

    def remove(self, item_id):
        with self._lock, self._db:
            self._db.execute('DELETE FROM outbox WHERE id = ?', (item_id,))

    def note_attempt(self, item_id, error):
        with self._lock, self._db:
            self._db.execute('UPDATE outbox SET attempts = attempts + 1, last_error = ? WHERE id = ?',
                             (str(error)[:200], item_id))

    def __len__(self):
        with self._lock:
            return self._db.execute('SELECT COUNT(*) FROM outbox').fetchone()[0]

    # ------------------------------------------------------------------ 백오프
    def due(self, now):
        return now >= self.next_try

    def failed(self, now):
        """전송 실패 1회 → 다음 시도 시각을 지수적으로 미룬다. 기다릴 초를 돌려준다."""
        self.failures += 1
        delay = backoff_delay(self.failures, self.base, self.cap)
        self.next_try = now + delay
        return delay

    def succeeded(self):
        self.failures = 0
        self.next_try = 0.0

    def close(self):
        with self._lock:
            self._db.close()
