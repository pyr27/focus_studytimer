"""E4 오프라인 큐 + 자동 재전송 단위 테스트 — 서버 없이 실행 (requests 는 가짜로 교체).

실행: cd Edge_System && python -m unittest tests/test_offline_queue.py
"""
import io
import os
import sys
import tempfile
import time
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

EDGE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EDGE))
for _name in ('cv2', 'numpy', 'requests'):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

import api_client  # noqa: E402
import offline_queue  # noqa: E402


class FakeRequestException(Exception):
    pass


class FakeServer:
    """켜고 끌 수 있는 가짜 서버. 받은 세션은 client_uuid 로 멱등 처리 (실제 서버와 같게)."""

    def __init__(self, up=True):
        self.up = up
        self.calls = []          # 실제로 도착한 API 요청 (method, path, json)
        self.sessions = {}       # client_uuid → payload
        self.status = None       # 강제로 돌려줄 HTTP 코드

    def post(self, url, data=None, timeout=None):  # 로그인
        if not self.up:
            raise FakeRequestException('connection refused')
        r = mock.Mock(status_code=200)
        r.json.return_value = {'token': 'tok'}
        return r

    def request(self, method, url, headers=None, timeout=None, json=None, **kw):
        if not self.up:
            raise FakeRequestException('connection refused')
        self.calls.append((method, url, json))
        if self.status:
            return mock.Mock(status_code=self.status, text='err')
        if url.endswith('/api/sessions/'):
            created = json['client_uuid'] not in self.sessions
            self.sessions.setdefault(json['client_uuid'], json)
            return mock.Mock(status_code=201 if created else 200, text='')
        return mock.Mock(status_code=201, text='')

    def module(self):
        return types.SimpleNamespace(post=self.post, request=self.request, RequestException=FakeRequestException)


def session(uuid='11111111-1111-1111-1111-111111111111'):
    return {'client_uuid': uuid, 'started_at': '2026-12-03T10:00:00.000+09:00',
            'ended_at': '2026-12-03T10:30:00.000+09:00', 'present_sec': 1800.0, 'distracted_sec': 60.0,
            'focus_sec': 1740.0}


class BackoffTest(unittest.TestCase):
    def test_exponential_with_cap(self):
        self.assertEqual([offline_queue.backoff_delay(n, 2, 300) for n in range(0, 11)],
                         [0, 2, 4, 8, 16, 32, 64, 128, 256, 300, 300])

    def test_queue_failed_and_succeeded(self):
        q = offline_queue.OfflineQueue(':memory:', base=2, cap=10)
        self.assertTrue(q.due(0))
        self.assertEqual(q.failed(100.0), 2)
        self.assertFalse(q.due(101.9))
        self.assertTrue(q.due(102.0))
        self.assertEqual(q.failed(102.0), 4)
        self.assertEqual(q.failed(106.0), 8)
        self.assertEqual(q.failed(114.0), 10)  # cap
        q.succeeded()
        self.assertTrue(q.due(0))
        q.close()

    def test_same_key_is_stored_once(self):
        q = offline_queue.OfflineQueue(':memory:')
        self.assertTrue(q.put('session:a', 'POST', '/api/sessions/', '세션', {'x': 1}))
        self.assertFalse(q.put('session:a', 'POST', '/api/sessions/', '세션', {'x': 1}))
        self.assertTrue(q.put('session:b', 'POST', '/api/sessions/', '세션', {'x': 2}))
        self.assertEqual(len(q), 2)
        self.assertEqual([i['body']['x'] for i in q.peek()], [1, 2])  # FIFO
        q.close()


class OfflineRetryTest(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer(up=False)
        p = mock.patch.object(api_client, 'requests', self.server.module())
        p.start()
        self.addCleanup(p.stop)
        self.out = io.StringIO()

    def client(self, queue_path=':memory:'):
        with redirect_stdout(self.out):
            c = api_client.ApiClient(host='http://srv', username='u', password='p', background=False,
                                     queue_path=queue_path)
        c.outbox.base, c.outbox.cap = 2, 300
        return c

    def test_fail_then_queue_then_recover_sends_exactly_once(self):
        c = self.client()
        with redirect_stdout(self.out):
            c.send_session(session())          # 서버 꺼짐 → 큐에 적재
            c.send_session(session())          # 같은 세션을 다시 넣어도 1건
            self.assertEqual(len(c.outbox), 1)
            self.assertEqual(self.server.calls, [])
            self.assertIn('오프라인 큐 보관 1건', self.out.getvalue())

            self.server.up = True              # 서버 복구
            now = c.outbox.next_try            # 백오프 시각이 됨
            self.assertEqual(c.flush(now=now), 1)
            self.assertEqual(c.flush(now=now + 100), 0)  # 이미 보냈으니 다시 안 보냄
        self.assertEqual(len(c.outbox), 0)
        self.assertEqual(len(self.server.calls), 1)
        self.assertEqual(self.server.calls[0][2]['client_uuid'], session()['client_uuid'])
        self.assertIn('오프라인 큐 1건 재전송 완료', self.out.getvalue())

    def test_no_retry_before_backoff(self):
        c = self.client()
        with redirect_stdout(self.out):
            c.send_session(session())
            first = c.outbox.next_try
            self.server.up = True
            self.assertEqual(c.flush(now=first - 0.5), 0)  # 아직 대기 중
            self.assertEqual(self.server.calls, [])
            self.assertEqual(c.flush(now=first), 1)

    def test_backoff_grows_while_server_down(self):
        c = self.client()
        with redirect_stdout(self.out):
            c.send_event('present_start', 1_700_000_000.0, 's1')
            delays = []
            for _ in range(4):
                before = c.outbox.next_try
                c.flush(now=before)
                delays.append(c.outbox.next_try - before)
        # 첫 실패(2초) 다음부터 두 배씩. next_try 는 큰 시각값이라 뺄셈에 부동소수 오차가 생긴다 → 근사 비교
        self.assertEqual(len(delays), 4)
        for got, want in zip(delays, [4, 8, 16, 32]):
            self.assertAlmostEqual(got, want, places=6)

    def test_order_events_before_session(self):
        c = self.client()
        with redirect_stdout(self.out):
            c.send_event('present_start', 1_700_000_000.0, 's1')
            c.send_event('present_end', 1_700_000_100.0, 's1')
            c.send_session(session('s1'))
            self.server.up = True
            self.assertEqual(c.flush(now=c.outbox.next_try), 3)
        paths = [call[1].rsplit('/api/', 1)[1] for call in self.server.calls]
        self.assertEqual(paths, ['events/', 'events/', 'sessions/'])

    def test_rejected_item_is_dropped_not_retried_forever(self):
        self.server.up = True
        self.server.status = 400
        c = self.client()
        with redirect_stdout(self.out):
            c.send_session(session())
        self.assertEqual(len(c.outbox), 0)
        self.assertIn('큐에서 뺌', self.out.getvalue())

    def test_server_error_is_retried(self):
        self.server.up = True
        self.server.status = 503
        c = self.client()
        with redirect_stdout(self.out):
            c.send_session(session())
            self.assertEqual(len(c.outbox), 1)
            self.server.status = None
            self.assertEqual(c.flush(now=c.outbox.next_try), 1)
        self.assertEqual(len(self.server.sessions), 1)

    def test_queue_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, 'queue.sqlite3')
            c1 = self.client(db)
            with redirect_stdout(self.out):
                c1.send_session(session())       # 서버 꺼짐 → 파일에 저장
                c1.close()                       # 프로그램 종료
            self.assertIn('다음 실행 때 재전송', self.out.getvalue())
            self.assertEqual(self.server.calls, [])

            self.server.up = True                # 다음 실행: 서버 켜짐
            c2 = self.client(db)                 # 시작하자마자 남은 것 전송
            self.assertIn('미전송 1건', self.out.getvalue())
            self.assertEqual(len(c2.outbox), 0)
            with redirect_stdout(self.out):
                c2.close()
        self.assertEqual(len(self.server.calls), 1)
        self.assertEqual(len(self.server.sessions), 1)

    def test_background_worker_retries_by_itself(self):
        with redirect_stdout(self.out):
            c = api_client.ApiClient(host='http://srv', username='u', password='p', background=True,
                                     queue_path=':memory:')
            c.TICK_SEC = 0.02
            c.outbox.base, c.outbox.cap = 0.05, 0.05
            c.send_session(session())
            deadline = time.monotonic() + 3
            while not c.outbox.failures and time.monotonic() < deadline:
                time.sleep(0.01)
            self.server.up = True                 # 서버가 켜지면 스레드가 알아서 재전송
            while len(c.outbox) and time.monotonic() < deadline:
                time.sleep(0.02)
            c.close()
        self.assertEqual(len(self.server.sessions), 1)


if __name__ == '__main__':
    unittest.main()
