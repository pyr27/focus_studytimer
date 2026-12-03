"""측정 시작/종료 제어 테스트 — 서버 · cv2 없이 실행.

- enabled=False 면 시간이 누적되지 않고 진행 중 세션은 닫혀 전송된다 (MeasureGate)
- 서버 연결 실패 시 마지막 제어값 유지, REMOTE_CONTROL=0 이면 항상 측정 (RemoteControl)
- 상태 보고 본문 (tracker_status / idle_status)
실행: cd Edge_System && python -m unittest tests/test_remote_control.py
"""
import io
import os
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
for _name in ('cv2', 'numpy', 'requests'):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

import presence  # noqa: E402
import remote_control  # noqa: E402

T0 = 1_700_000_000.0


def run(gate, start, end, enabled, owner=True, phone=False, fps=10):
    events = []
    for k in range(int(round((end - start) * fps))):
        events += gate.step(T0 + start + k / fps, enabled, owner, phone)
    return events


class MeasureGateTest(unittest.TestCase):
    def setUp(self):
        self.tr = presence.FocusTracker(absent_sec=30, confirm_frames=3, phone_sec=10, phone_gap_sec=1)
        self.gate = presence.MeasureGate(self.tr)

    def test_disabled_accumulates_nothing(self):
        ev = run(self.gate, 0, 120, enabled=False, owner=True, phone=True)  # 2분 동안 앉아 있어도
        self.assertEqual(ev, [])
        self.assertEqual(self.tr.state, presence.IDLE)
        self.assertIsNone(self.tr.totals(T0 + 120))
        self.assertEqual(self.tr.sessions, [])

    def test_disable_closes_open_session_once_and_stops_counting(self):
        run(self.gate, 0, 60, enabled=True)                       # 0.2s 시작, 59.9s 마지막 인식
        ev = run(self.gate, 60, 180, enabled=False)                # 측정 종료 후 2분 더 앉아 있음
        ends = [info for kind, info in ev if kind == 'session_end']
        self.assertEqual(len(ends), 1)
        self.assertAlmostEqual(ends[0]['present_sec'], 59.9 - 0.2, places=6)  # 종료 이후 시간은 포함 안 됨
        self.assertEqual(self.tr.state, presence.IDLE)
        self.assertEqual(len(self.tr.sessions), 1)

    def test_disable_while_distracted_sends_distracted_end_first(self):
        run(self.gate, 0, 10, enabled=True)
        run(self.gate, 10, 25, enabled=True, phone=True)
        ev = run(self.gate, 25, 26, enabled=False)
        self.assertEqual([k for k, _ in ev], ['distracted_end', 'session_end'])

    def test_reenable_starts_new_session(self):
        run(self.gate, 0, 30, enabled=True)
        run(self.gate, 30, 60, enabled=False)
        ev = run(self.gate, 60, 70, enabled=True)
        self.assertEqual([k for k, _ in ev], ['session_start'])
        self.assertAlmostEqual(self.tr.started_at, T0 + 60.2, places=6)  # 재시작 후 CONFIRM_FRAMES 다시
        self.assertAlmostEqual(self.tr.totals(T0 + 70)['present_sec'], 70 - 60.2, places=6)

    def test_status_bodies(self):
        self.assertEqual(presence.idle_status(False)['state'], 'IDLE')
        run(self.gate, 0, 20, enabled=True)
        s = presence.tracker_status(self.tr, T0 + 20)
        self.assertEqual((s['state'], s['measuring']), ('PRESENT', True))
        self.assertAlmostEqual(s['present_sec'], 19.8, places=1)
        self.assertTrue(s['session_started_at'].startswith('20'))


def resp(enabled=None, status=200, bad_json=False):
    r = mock.Mock(status_code=status)
    if bad_json:
        r.json.side_effect = ValueError
    else:
        r.json.return_value = {'enabled': enabled}
    return r


class RemoteControlTest(unittest.TestCase):
    def make(self, responses, active=True, snapshot=None):
        """responses: GET /api/control/ 결과 목록 (None = 연결 실패)."""
        client = mock.Mock()
        it = iter(responses)

        def request(method, path, what, quiet=False, **kw):
            return next(it) if method == 'GET' else mock.Mock(status_code=200)

        client.request.side_effect = request
        with redirect_stdout(io.StringIO()):
            rc = remote_control.RemoteControl(client, snapshot=snapshot, interval=5, active=active, start=False)
        return rc, client

    def poll(self, rc, n=1):
        with redirect_stdout(io.StringIO()) as out:
            for _ in range(n):
                rc.poll_once()
        return out.getvalue()

    def test_starts_waiting_until_value_received(self):
        rc, _ = self.make([None])
        self.assertFalse(rc.enabled)
        self.poll(rc)
        self.assertFalse(rc.enabled)

    def test_follows_server_value(self):
        rc, _ = self.make([resp(True), resp(False)])
        self.assertIn('측정 시작', self.poll(rc))
        self.assertTrue(rc.enabled)
        self.poll(rc)
        self.assertFalse(rc.enabled)

    def test_keeps_last_value_when_server_unreachable(self):
        rc, _ = self.make([resp(True), None, None, resp(status=500, bad_json=True), resp(True)])
        self.poll(rc)
        out = self.poll(rc, 3)            # 연결 실패 3번
        self.assertTrue(rc.enabled)       # 마지막 값(True) 유지
        self.assertEqual(out.count('마지막 값 유지'), 1)  # 경고는 한 번만
        self.assertIn('복구', self.poll(rc))
        self.assertTrue(rc.enabled)

    def test_keeps_false_when_unreachable(self):
        rc, _ = self.make([resp(False), None])
        self.poll(rc, 2)
        self.assertFalse(rc.enabled)

    def test_remote_control_0_always_measures_and_skips_control_get(self):
        with mock.patch.dict(os.environ, {'REMOTE_CONTROL': '0'}):
            self.assertFalse(remote_control.remote_control_active())
        rc, client = self.make([], active=False, snapshot=lambda: {'state': 'IDLE'})
        self.assertTrue(rc.enabled)
        self.poll(rc, 2)
        methods = [c[0][0] for c in client.request.call_args_list]
        self.assertEqual(methods, ['PUT', 'PUT'])  # 상태 보고만, 제어값 GET 없음
        self.assertTrue(rc.enabled)

    def test_reports_status_snapshot_quietly(self):
        snap = {'state': 'PRESENT', 'measuring': True, 'present_sec': 12.0}
        rc, client = self.make([resp(True)], snapshot=lambda: snap)
        self.poll(rc)
        put = client.request.call_args_list[0]
        self.assertEqual(put[0][:2], ('PUT', '/api/status/'))
        self.assertEqual(put[1]['json'], snap)
        self.assertTrue(put[1]['quiet'])

    def test_snapshot_error_does_not_break_polling(self):
        def broken():
            raise RuntimeError('x')
        rc, _ = self.make([resp(True)], snapshot=broken)
        self.poll(rc)
        self.assertTrue(rc.enabled)


class PresenceIntegrationTest(unittest.TestCase):
    """PresenceDetection.update 의 대기 분기: 얼굴 식별을 호출하지 않고 세션만 닫는다."""

    def make(self, enabled):
        pd = object.__new__(presence.PresenceDetection)
        pd.enabled = True
        pd.control = types.SimpleNamespace(enabled=enabled)
        pd.client = mock.Mock()
        pd.reporter = presence.SessionReporter(pd.client)
        pd.upload_posts = False
        pd.tracker = presence.FocusTracker(absent_sec=30, confirm_frames=1)
        pd.gate = presence.MeasureGate(pd.tracker)
        pd.is_owner = mock.Mock(return_value=(True, True))   # (얼굴로 확인, 본인 있음)
        pd.track = presence.OwnerTrack()
        pd.basis = presence.FACE
        pd.draw = mock.Mock()
        pd.others = 0
        pd.font = None
        return pd

    def test_paused_frame_skips_face_recognition(self):
        pd = self.make(enabled=False)
        with redirect_stdout(io.StringIO()):
            pd.update(frame=None, det=[], names=['person'], save_dir='x')
        pd.is_owner.assert_not_called()
        self.assertEqual(pd.last['state'], presence.PAUSED)
        self.assertEqual(pd.status_snapshot()['measuring'], False)
        pd.client.send_session.assert_not_called()

    def test_toggle_off_sends_session(self):
        pd = self.make(enabled=True)
        with redirect_stdout(io.StringIO()):
            for _ in range(3):
                pd.update(frame=None, det=[], names=['person'], save_dir='x')
            self.assertEqual(pd.status_snapshot()['state'], 'PRESENT')
            pd.control.enabled = False
            pd.update(frame=None, det=[], names=['person'], save_dir='x')
        pd.client.send_session.assert_called_once()
        self.assertEqual(pd.status_snapshot()['state'], 'IDLE')


if __name__ == '__main__':
    unittest.main()
