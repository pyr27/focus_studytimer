"""종료 순서 테스트 (12/3 측정 중 종료 → 마지막 세션 유실 수정) — 서버 · 카메라 · cv2 · torch 없이.

- 종료 순서 고정: 진행 중 세션 닫기 → 큐 저장 → 전송 시도 → 큐 닫기 (presence.shutdown)
- 서버가 꺼져 있으면 세션 · 이벤트가 큐 파일에 남고, 켜져 있으면 바로 전송된다
- 큐가 닫힌 뒤에는 닫힌 DB 에 put 하지 않는다 (예전 순서로 불려도 예외 없이 큐 파일에 보관)
- 상주 실행기: 측정 중 --stop(정지 파일)을 보면 측정 루프가 끝난다 (예전엔 20초 뒤 강제 종료)
- 측정 루프에서 예외가 나도 진행 중 세션을 닫는다
실행: cd Edge_System && python -m unittest tests/test_shutdown.py
"""
import io
import sys
import tempfile
import threading
import time
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

EDGE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EDGE))
sys.path.insert(0, str(EDGE / 'tests'))
for _name in ('cv2', 'numpy', 'requests'):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

import api_client  # noqa: E402
import edge_engine  # noqa: E402
import focus_launcher as fl  # noqa: E402
import offline_queue  # noqa: E402
import presence  # noqa: E402
from test_offline_queue import FakeServer  # noqa: E402

T0 = 1_800_000_000.0   # 2027-01 (Windows 의 datetime.astimezone 은 아주 작은 epoch 를 못 다룸)


def running_pd(client):
    """측정 중인 PresenceDetection (cv2 · 얼굴 모델 없이): 세션이 시작돼 present_start 가 큐에 들어간 상태."""
    pd = presence.PresenceDetection.__new__(presence.PresenceDetection)
    pd.enabled = True
    pd.tracker = presence.FocusTracker(absent_sec=30, confirm_frames=3)
    pd.reporter = presence.SessionReporter(client)
    for t in (T0, T0 + 0.1, T0 + 0.2, T0 + 60):
        for kind, info in pd.tracker.step(t, True):
            pd.reporter.handle(kind, info)
    return pd


def spy(client):
    """원래 큐(outbox)의 put · close 호출 순서를 기록."""
    log, q = [], client.outbox
    put, close = q.put, q.close
    q.put = lambda *a, **kw: log.append('put') or put(*a, **kw)
    q.close = lambda: log.append('close') or close()
    return log


class ShutdownOrderTest(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer(up=False)
        p = mock.patch.object(api_client, 'requests', self.server.module())
        p.start()
        self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / 'queue.sqlite3')
        self.out = io.StringIO()

    def client(self, background=True):
        with redirect_stdout(self.out):
            c = api_client.ApiClient(host='http://srv', username='u', password='p', background=background,
                                     queue_path=self.db, login=False)
        c.TICK_SEC = 0.02
        return c

    def left_in_queue(self):
        q = offline_queue.OfflineQueue(self.db)
        try:
            return [(i['path'], i['body'].get('type')) for i in q.peek()]
        finally:
            q.close()

    def test_server_down_session_and_events_stay_in_queue(self):
        c = self.client()
        with redirect_stdout(self.out):
            pd = running_pd(c)
            log = spy(c)
            presence.shutdown(pd, c, timeout=1.0)
        self.assertEqual(self.left_in_queue(), [('/api/events/', 'present_start'), ('/api/events/', 'present_end'),
                                                ('/api/sessions/', None)])
        self.assertEqual(log, ['put', 'put', 'close'])         # 세션 닫기 · 큐 저장 → 그 다음에 큐 닫기
        self.assertIn('종료 시 진행 중 세션 저장', self.out.getvalue())

    def test_server_up_session_is_sent_before_queue_closes(self):
        self.server.up = True
        c = self.client()
        with redirect_stdout(self.out):
            pd = running_pd(c)
            deadline = time.monotonic() + 3
            while len(c.outbox) and time.monotonic() < deadline:   # present_start 는 이미 전송
                time.sleep(0.01)
            log = spy(c)
            presence.shutdown(pd, c, timeout=2.0)
        self.assertEqual(self.left_in_queue(), [])
        self.assertEqual(len(self.server.sessions), 1)
        self.assertEqual([call[2].get('type') for call in self.server.calls if call[1].endswith('/api/events/')],
                         ['present_start', 'present_end'])
        self.assertEqual(log[-1], 'close')

    def test_close_retries_once_even_during_backoff(self):
        c = self.client()
        with redirect_stdout(self.out):
            pd = running_pd(c)
            deadline = time.monotonic() + 3
            while not c.outbox.failures and time.monotonic() < deadline:
                time.sleep(0.01)
            c.outbox.base = c.outbox.cap = 300               # 다음 재전송은 5분 뒤 — 그래도 종료 때 한 번 보낸다
            self.server.up = True
            presence.shutdown(pd, c, timeout=2.0)
        self.assertEqual(self.left_in_queue(), [])
        self.assertEqual(len(self.server.sessions), 1)

    def test_old_order_does_not_touch_closed_queue(self):
        """12/3: client.close() 가 먼저, 그 뒤 PresenceDetection.close() → 예전엔 sqlite3.ProgrammingError."""
        c = self.client()
        with redirect_stdout(self.out):
            pd = running_pd(c)
            log = spy(c)
            c.close(timeout=1.0)
            pd.close()                                          # 예외 없어야 함
        self.assertEqual(log, ['close'])                        # 닫힌 큐에는 put 하지 않음
        self.assertEqual([p for p, _ in self.left_in_queue()], ['/api/events/', '/api/events/', '/api/sessions/'])
        self.assertIn('닫힌 뒤 들어와', self.out.getvalue())

    def test_shutdown_twice_and_idle_is_safe(self):
        c = self.client(background=False)
        with redirect_stdout(self.out):
            pd = running_pd(c)
            presence.shutdown(pd, c)
            presence.shutdown(pd, c)                            # detect.py: 정상 종료 + atexit
        self.assertEqual(len(self.left_in_queue()), 3)

    def test_client_still_closed_when_session_close_fails(self):
        c = self.client(background=False)
        pd = mock.Mock()
        pd.close.side_effect = RuntimeError('boom')
        with redirect_stdout(self.out), self.assertRaises(RuntimeError):
            presence.shutdown(pd, c)
        self.assertTrue(c._closed)

    def test_memory_queue_late_put_only_warns(self):
        with redirect_stdout(self.out):
            c = api_client.ApiClient(host='http://srv', background=False, queue_path=':memory:', login=False)
            c.close()
            c.send_event("present_end", T0, "u-1")
        self.assertIn('메모리 큐', self.out.getvalue())

    def test_no_atexit_hooks_left(self):
        """종료 순서는 shutdown 한 곳에서 — PresenceDetection · ApiClient 는 atexit 에 스스로 등록하지 않는다."""
        with mock.patch('atexit.register') as reg, redirect_stdout(self.out):
            c = api_client.ApiClient(host='http://srv', background=True, queue_path=':memory:', login=False)
            c.close()
        reg.assert_not_called()
        self.assertNotIn('atexit.register', (EDGE / 'presence.py').read_text(encoding='utf-8'))


class ResidentStopWhileMeasuringTest(unittest.TestCase):
    def test_stop_file_ends_measurement(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        stop = Path(tmp.name) / 'launcher.stop'
        faces = Path(tmp.name) / 'faces'
        faces.mkdir()
        (faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
        seen = {}

        class WaitingEngine:
            hint = ''

            def measure(self, client, username, stop_event, detect_sec=None, on_status=None):
                t = time.monotonic()
                seen['stopped'] = stop_event.wait(5)            # 측정 루프는 stop_event 만 본다
                seen['sec'] = time.monotonic() - t
                return 'stop' if seen['stopped'] else 'disabled'

        r = fl.Resident(fl.Session('http://h', 'pyr', 'tok'), WaitingEngine(), mock.Mock(),
                        control_fn=lambda *a: (True, 'ok', None), status_fn=lambda *a: 'ok', faces_dir=faces,
                        out=lambda *a: None, poll_sec=0.01, stop_file=stop)
        threading.Timer(0.2, stop.touch).start()
        self.assertEqual(r.step(), 'stop')
        self.assertTrue(seen['stopped'])
        self.assertLess(seen['sec'], 2.0)


class EngineExceptionClosesSessionTest(unittest.TestCase):
    def test_exception_in_loop_still_closes_session(self):
        """측정 루프에서 예외 → finally 에서 pd.close() (예전엔 result 기본값 'disabled' 라 건너뜀)."""
        closed = []

        class FakePD:
            username = 'x'
            enabled = False
            THRESHOLD = 70

            def __init__(self, client):
                self.control = None

            def close(self):
                closed.append(True)

        class FakeCap:
            def isOpened(self):
                return True

            def read(self):
                raise RuntimeError('camera unplugged')

            def release(self):
                pass

        rc = mock.Mock()
        fakes = {
            'cv2': types.SimpleNamespace(VideoCapture=lambda *a: FakeCap(), CAP_DSHOW=700),
            'torch': types.ModuleType('torch'),
            'changedetection': types.SimpleNamespace(ChangeDetection=mock.Mock()),
            'preview': types.SimpleNamespace(PreviewWindow=lambda: types.SimpleNamespace(enabled=False)),
            'presence': types.SimpleNamespace(PresenceDetection=FakePD),
            'remote_control': types.SimpleNamespace(RemoteControl=lambda *a, **kw: rc),
            'utils.augmentations': types.SimpleNamespace(letterbox=None),
            'utils.general': types.SimpleNamespace(non_max_suppression=None, scale_boxes=None),
            'ultralytics.utils.plotting': types.SimpleNamespace(Annotator=None, colors=None),
        }
        engine = edge_engine.MeasureEngine(out=lambda *a: None)
        engine.model, engine.names, engine.stride, engine.pt = object(), {0: 'person'}, 32, True
        engine.loaded.set()
        with mock.patch.dict(sys.modules, fakes), mock.patch.object(edge_engine, 'EDGE_DIR', Path(tempfile.gettempdir())):
            with self.assertRaises(RuntimeError):
                engine.measure(mock.Mock(), 'pyr', threading.Event())
        self.assertEqual(closed, [True])
        rc.stop.assert_called_once()


if __name__ == '__main__':
    unittest.main()
