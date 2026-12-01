"""E3 Edge → 서버 전송 단위 테스트 — 서버 없이 실행 (requests 는 가짜로 교체, cv2 없어도 됨).

실행: cd Edge_System && python -m unittest tests/test_api_client.py
"""
import io
import os
import sys
import tempfile
import types
import unittest
import uuid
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
import frame_logger  # noqa: E402
import presence  # noqa: E402


class FakeRequestException(Exception):
    pass


class FakeConnectionError(FakeRequestException):
    pass


def resp(status, payload=None, text=''):
    r = mock.Mock(status_code=status, text=text)
    r.json.return_value = payload if payload is not None else {}
    return r


def fake_requests(post=None, request=None):
    """requests 모듈 대역: post(로그인) / request(API) 동작만 지정."""
    return types.SimpleNamespace(post=mock.Mock(side_effect=post), request=mock.Mock(side_effect=request),
                                 RequestException=FakeRequestException)


def refused(*a, **kw):
    raise FakeConnectionError('connection refused')


def ok_login(*a, **kw):
    return resp(200, {'token': 'tok123'})


class ApiClientTest(unittest.TestCase):
    def make(self, fake, **kw):
        self.patch = mock.patch.object(api_client, 'requests', fake)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.out = io.StringIO()
        with redirect_stdout(self.out):
            return api_client.ApiClient(host='http://srv', username='u', password='p', background=False,
                                         queue_path=':memory:', **kw)

    def test_server_down_does_not_raise(self):
        fake = fake_requests(post=refused)
        c = self.make(fake)
        self.assertIsNone(c.token)
        self.assertIn('서버 연결 실패', self.out.getvalue())
        with redirect_stdout(self.out):
            self.assertIsNone(c.request('POST', '/api/sessions/', '세션', json={}))  # 재시도 대기 중 → 건너뜀
        self.assertIn('전송 건너뜀', self.out.getvalue())
        fake.request.assert_not_called()

    def test_login_rejected_400_does_not_raise_or_retry(self):
        fake = fake_requests(post=lambda *a, **kw: resp(400, {'non_field_errors': ['x']}))
        c = self.make(fake, retry_login_sec=0.001)
        with redirect_stdout(self.out):
            c.request('POST', '/api/events/', '이벤트', json={})
            c.request('POST', '/api/events/', '이벤트', json={})
        self.assertIn('로그인 실패 HTTP 400', self.out.getvalue())
        self.assertEqual(fake.post.call_count, 1)  # 계정 거부는 다시 시도하지 않음

    def test_retry_login_after_interval(self):
        calls = iter([FakeConnectionError('down'), resp(200, {'token': 'tok123'})])

        def post(*a, **kw):
            r = next(calls)
            if isinstance(r, Exception):
                raise r
            return r

        fake = fake_requests(post=post, request=lambda *a, **kw: resp(201))
        with mock.patch.object(api_client.time, 'monotonic', side_effect=[100.0, 100.0 + 31]):
            c = self.make(fake, retry_login_sec=30)
            with redirect_stdout(self.out):
                res = c.request('POST', '/api/sessions/', '세션', json={'a': 1})
        self.assertEqual(c.token, 'tok123')
        self.assertEqual(res.status_code, 201)

    def test_success_sends_token_and_json(self):
        fake = fake_requests(post=ok_login, request=lambda *a, **kw: resp(201))
        c = self.make(fake)
        with redirect_stdout(self.out):
            c.send_session({'client_uuid': 'x'})
            c.send_event('present_start', 1_700_000_000.0, 'sess-1')
        (m1, u1), kw1 = fake.request.call_args_list[0][0], fake.request.call_args_list[0][1]
        self.assertEqual((m1, u1), ('POST', 'http://srv/api/sessions/'))
        self.assertEqual(kw1['headers']['Authorization'], 'Token tok123')
        self.assertEqual(kw1['json'], {'client_uuid': 'x'})
        kw2 = fake.request.call_args_list[1][1]
        self.assertEqual(fake.request.call_args_list[1][0][1], 'http://srv/api/events/')
        self.assertEqual(kw2['json']['type'], 'present_start')
        self.assertEqual(kw2['json']['session_uuid'], 'sess-1')
        self.assertRegex(kw2['json']['at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d$')

    def test_http_error_warns_only(self):
        fake = fake_requests(post=ok_login, request=lambda *a, **kw: resp(500, text='boom'))
        c = self.make(fake)
        with redirect_stdout(self.out):
            self.assertIsNone(c.request('POST', '/api/sessions/', '세션', json={}))
        self.assertIn('HTTP 500', self.out.getvalue())

    def test_request_exception_warns_only(self):
        fake = fake_requests(post=ok_login, request=refused)
        c = self.make(fake)
        with redirect_stdout(self.out):
            self.assertIsNone(c.request('POST', '/api/events/', '이벤트', json={}))
        self.assertIn('전송 실패: FakeConnectionError', self.out.getvalue())

    def test_401_drops_token_and_relogins(self):
        statuses = iter([401, 201])
        fake = fake_requests(post=ok_login, request=lambda *a, **kw: resp(next(statuses)))
        c = self.make(fake)
        with redirect_stdout(self.out):
            c.request('GET', '/api/sessions/', '목록')
            self.assertIsNone(c.token)
            c.request('GET', '/api/sessions/', '목록')
        self.assertEqual(fake.post.call_count, 2)

    def test_background_worker_keeps_order_and_flushes(self):
        fake = fake_requests(post=ok_login, request=lambda *a, **kw: resp(201))
        with mock.patch.object(api_client, 'requests', fake), redirect_stdout(io.StringIO()):
            c = api_client.ApiClient(host='http://srv', username='u', password='p', background=True,
                                     queue_path=':memory:')
            for t in ('present_start', 'distracted_start', 'distracted_end', 'present_end'):
                c.send_event(t, 1_700_000_000.0)
            c.close()
        types_sent = [call[1]['json']['type'] for call in fake.request.call_args_list]
        self.assertEqual(types_sent, ['present_start', 'distracted_start', 'distracted_end', 'present_end'])

    def test_worker_survives_exception(self):
        fake = fake_requests(post=ok_login, request=lambda *a, **kw: resp(201))
        with mock.patch.object(api_client, 'requests', fake), redirect_stdout(io.StringIO()) as out:
            c = api_client.ApiClient(host='http://srv', username='u', password='p', background=True,
                                     queue_path=':memory:')
            c.submit(lambda: 1 / 0)
            c.send_event('present_start', 1_700_000_000.0)
            c.close()
        self.assertIn('ZeroDivisionError', out.getvalue())
        self.assertEqual(fake.request.call_count, 1)


class FakeClient:
    def __init__(self):
        self.events, self.sessions = [], []

    def send_event(self, type_, at_ts, session_uuid=None):
        self.events.append((type_, at_ts, session_uuid))

    def send_session(self, payload):
        self.sessions.append(payload)


def run(tracker, reporter, start, end, owner, phone=False, fps=10):
    for k in range(int(round((end - start) * fps))):
        for kind, info in tracker.step(start + k / fps, owner, phone):
            reporter.handle(kind, info)


class SessionReporterTest(unittest.TestCase):
    T0 = 1_700_000_000.0

    def setUp(self):
        self.client = FakeClient()
        self.rep = presence.SessionReporter(self.client)
        self.tr = presence.FocusTracker(absent_sec=30, confirm_frames=3, phone_sec=10, phone_gap_sec=1)

    def test_full_session_sends_events_then_session(self):
        t = self.T0
        run(self.tr, self.rep, t, t + 10, True)
        run(self.tr, self.rep, t + 10, t + 30, True, phone=True)
        run(self.tr, self.rep, t + 30, t + 50, True)
        run(self.tr, self.rep, t + 50, t + 90, False)
        kinds = [e[0] for e in self.client.events]
        self.assertEqual(kinds, ['present_start', 'distracted_start', 'distracted_end', 'present_end'])
        uuids = {e[2] for e in self.client.events}
        self.assertEqual(len(uuids), 1)
        self.assertEqual(len(self.client.sessions), 1)
        s = self.client.sessions[0]
        self.assertEqual(s['client_uuid'], uuids.pop())
        uuid.UUID(s['client_uuid'])
        self.assertAlmostEqual(s['present_sec'], 49.9 - 0.2, places=3)
        self.assertAlmostEqual(s['distracted_sec'], 19.9, places=3)
        self.assertAlmostEqual(s['focus_sec'], s['present_sec'] - s['distracted_sec'], places=3)
        self.assertEqual(s['started_at'], api_client.iso(t + 0.2))
        self.assertEqual(self.client.events[-1][1], t + 49.9)  # present_end = 마지막 인식 시각

    def test_session_end_while_distracted_sends_distracted_end_first(self):
        t = self.T0
        run(self.tr, self.rep, t, t + 10, True)
        run(self.tr, self.rep, t + 10, t + 25, True, phone=True)
        run(self.tr, self.rep, t + 25, t + 60, False)
        self.assertEqual([e[0] for e in self.client.events][-2:], ['distracted_end', 'present_end'])

    def test_each_session_gets_new_uuid(self):
        t = self.T0
        run(self.tr, self.rep, t, t + 10, True)
        run(self.tr, self.rep, t + 10, t + 50, False)
        run(self.tr, self.rep, t + 50, t + 60, True)
        run(self.tr, self.rep, t + 60, t + 100, False)
        self.assertEqual(len({s['client_uuid'] for s in self.client.sessions}), 2)

    def test_finish_closes_open_session(self):
        t = self.T0
        run(self.tr, self.rep, t, t + 20, True)
        for kind, info in self.tr.finish():
            self.rep.handle(kind, info)
        self.assertEqual(len(self.client.sessions), 1)
        self.assertAlmostEqual(self.client.sessions[0]['present_sec'], 19.9 - 0.2, places=3)
        self.assertEqual(self.tr.finish(), [])


class ChangeDetectionTest(unittest.TestCase):
    def test_init_survives_server_down(self):
        import changedetection
        fake = fake_requests(post=refused)
        with mock.patch.object(api_client, 'requests', fake), redirect_stdout(io.StringIO()) as out:
            cd = changedetection.ChangeDetection(['person', 'cell phone'],
                                                 api_client.ApiClient(host='http://srv', background=False,
                                                                      queue_path=':memory:'))
        self.assertIsNone(cd.client.token)
        self.assertIn('서버 연결 실패', out.getvalue())


class PathTest(unittest.TestCase):
    def test_faces_and_logs_are_relative_to_edge_dir(self):
        self.assertEqual(presence.FACES_DIR, EDGE / 'faces')
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('LOG_DIR', None)
            os.chdir(tmp)
            try:
                self.assertEqual(frame_logger.default_log_dir(), EDGE / 'logs')
            finally:
                os.chdir(cwd)

    def test_log_dir_env_override(self):
        with mock.patch.dict(os.environ, {'LOG_DIR': 'custom'}):
            self.assertEqual(frame_logger.default_log_dir(), Path('custom'))


if __name__ == '__main__':
    unittest.main()
