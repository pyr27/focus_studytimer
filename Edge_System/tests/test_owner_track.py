"""#15 본인 위치 유지(presence.OwnerTrack) 테스트 — 카메라 없이 박스 · 얼굴 판정만으로.

- 얼굴은 안 보이지만 같은 자리에 사람이 있으면 → 재석 유지 (고개 숙임)
- 사람 박스가 사라지면 → 지금처럼 ABSENT_SEC 뒤 자리 비움 (세션 종료 시각은 마지막으로 있던 시각)
- 그 자리에서 다른 사람 얼굴이 CONFIRM_FRAMES 연속 → 본인 아님으로 전환
- 세션 시작은 여전히 얼굴로만, OWNER_TRACK=0 이면 예전과 같음
- PresenceDetection.update 배선 (detect.py · 상주 실행기가 같이 쓰는 경로): owner_seen 은 얼굴 원재료, owner_basis 근거
실행: cd Edge_System && python -m unittest tests/test_owner_track.py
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

import evaluate  # noqa: E402
import params  # noqa: E402
import presence  # noqa: E402
import replay_tune as rt  # noqa: E402
from presence import FACE, IDLE, NONE, PRESENT, TRACK, FocusTracker, MeasureGate, OwnerTrack, iou  # noqa: E402

SEAT = (100, 50, 400, 480)          # 본인이 앉은 자리 (person 박스)
SEAT_DOWN = (105, 80, 405, 480)     # 고개를 숙여 조금 내려간 박스
ELSEWHERE = (500, 50, 640, 480)     # 다른 자리
FPS = 5


def run(frames, track_on=True, absent_sec=30.0, confirm=3):
    """frames: [(t, persons)] → (프레임별 (상태, 근거), 세션 목록). 실시간과 같은 순서 (OwnerTrack → MeasureGate)."""
    tracker = FocusTracker(absent_sec, confirm)
    gate = MeasureGate(tracker)
    track = OwnerTrack(track_on, other_frames=confirm)
    out, sessions = [], []
    for t, persons in frames:
        present, basis, _ = track.update(t, tracker.state != IDLE, persons)
        sessions += [info for kind, info in gate.step(t, True, present) if kind == 'session_end']
        if tracker.state == IDLE:
            track.reset()
        out.append((tracker.state, basis))
    sessions += [info for kind, info in tracker.finish() if kind == 'session_end']
    return out, sessions


def span(a, b, persons):
    return [(a + k / FPS, persons) for k in range(int((b - a) * FPS))]


FACE_AT_SEAT = [(SEAT, True, False)]
HEAD_DOWN = [(SEAT_DOWN, False, False)]     # 얼굴 못 찾음, 사람은 같은 자리
OTHER_AT_SEAT = [(SEAT, False, True)]       # 같은 자리에 다른 사람 얼굴


class IouTest(unittest.TestCase):
    def test_iou(self):
        self.assertAlmostEqual(iou(SEAT, SEAT), 1.0)
        self.assertEqual(iou(SEAT, ELSEWHERE), 0.0)
        self.assertGreater(iou(SEAT, SEAT_DOWN), 0.8)
        self.assertEqual(iou((0, 0, 0, 0), (0, 0, 0, 0)), 0.0)


class OwnerTrackTest(unittest.TestCase):
    def test_head_down_keeps_present(self):
        """얼굴 10초 → 고개 숙임 60초(ABSENT_SEC 30 의 두 배) → 계속 재석, 근거는 위치."""
        out, sessions = run(span(0, 10, FACE_AT_SEAT) + span(10, 70, HEAD_DOWN))
        self.assertTrue(all(s == PRESENT for s, _ in out[3:]))
        self.assertEqual({b for _, b in out[50:]}, {TRACK})
        self.assertEqual(len(sessions), 1)
        self.assertAlmostEqual(sessions[0]['present_sec'], 70 - 1 / FPS - 2 / FPS, places=3)

    def test_head_down_old_rule_goes_idle(self):
        """OWNER_TRACK=0: 예전처럼 30초 뒤 자리 비움, 세션은 마지막 얼굴 인식 시각에 끝."""
        out, sessions = run(span(0, 10, FACE_AT_SEAT) + span(10, 70, HEAD_DOWN), track_on=False)
        self.assertEqual(out[-1][0], IDLE)
        self.assertAlmostEqual(sessions[0]['ended_at'], 10 - 1 / FPS, places=3)
        self.assertEqual({b for _, b in out[50:]}, {NONE})

    def test_person_leaves_goes_absent(self):
        """사람 박스가 사라지면 ABSENT_SEC 뒤 자리 비움 — 세션 끝은 사람이 마지막으로 있던 시각 (자리 비움 감지 그대로)."""
        frames = span(0, 10, FACE_AT_SEAT) + span(10, 20, HEAD_DOWN) + span(20, 80, [])
        out, sessions = run(frames)
        self.assertEqual(out[-1][0], IDLE)
        self.assertEqual(len(sessions), 1)
        self.assertAlmostEqual(sessions[0]['ended_at'], 20 - 1 / FPS, places=3)
        idle_at = next(t for (t, _), (s, _) in zip(frames, out) if t > 20 and s == IDLE)
        self.assertAlmostEqual(idle_at, 20 - 1 / FPS + 30 + 1 / FPS, places=3)   # 그 뒤 ABSENT_SEC

    def test_person_back_without_face_does_not_resume(self):
        """박스가 GAP(1초) 넘게 사라졌다 돌아오면 위치를 잊었으므로 얼굴로 다시 확인돼야 '있음'."""
        frames = span(0, 5, FACE_AT_SEAT) + span(5, 8, []) + span(8, 60, HEAD_DOWN)
        out, _ = run(frames)
        self.assertEqual({b for _, b in out[8 * FPS:]}, {NONE})
        self.assertEqual(out[-1][0], IDLE)

    def test_short_flicker_is_tolerated(self):
        """YOLO 가 person 을 1초 이하로 놓쳐도 위치는 유지된다."""
        frames = span(0, 5, FACE_AT_SEAT) + span(5, 10, HEAD_DOWN) + span(10, 10.6, []) + span(10.6, 50, HEAD_DOWN)
        out, _ = run(frames)
        self.assertEqual(out[-1], (PRESENT, TRACK))

    def test_other_person_switches(self):
        """같은 자리에서 다른 사람 얼굴이 CONFIRM_FRAMES(3) 연속 → 위치 유지 끝 → ABSENT_SEC 뒤 자리 비움."""
        frames = span(0, 5, FACE_AT_SEAT) + span(5, 15, HEAD_DOWN) + span(15, 60, OTHER_AT_SEAT)
        out, sessions = run(frames)
        i = 15 * FPS
        self.assertEqual([b for _, b in out[i:i + 4]], [TRACK, TRACK, NONE, NONE])   # 2프레임까지는 오인식으로 보고 유지
        self.assertEqual(out[-1][0], IDLE)
        self.assertAlmostEqual(sessions[0]['ended_at'], 15 + 1 / FPS, places=3)

    def test_single_misjudged_face_keeps_track(self):
        """다른 사람 판정이 1~2프레임만 나오면 계속 본인 위치로 유지."""
        frames = span(0, 5, FACE_AT_SEAT) + span(5, 10, HEAD_DOWN) + span(10, 10.4, OTHER_AT_SEAT) + span(10.4, 40, HEAD_DOWN)
        out, _ = run(frames)
        self.assertEqual(out[-1], (PRESENT, TRACK))

    def test_session_start_needs_face(self):
        """세션 밖에서는 사람만 있어서는 시작하지 않는다."""
        out, sessions = run(span(0, 20, HEAD_DOWN))
        self.assertEqual({s for s, _ in out}, {IDLE})
        self.assertEqual(sessions, [])

    def test_other_seat_is_not_owner(self):
        """기억한 자리와 겹치지 않는 사람은 본인으로 보지 않는다."""
        out, _ = run(span(0, 5, FACE_AT_SEAT) + span(5, 50, [(ELSEWHERE, False, False)]))
        self.assertEqual(out[-1][0], IDLE)

    def test_picks_overlapping_box_among_many(self):
        tr = OwnerTrack()
        tr.update(0.0, True, FACE_AT_SEAT)
        present, basis, idx = tr.update(0.2, True, [(ELSEWHERE, False, False), (SEAT_DOWN, False, False)])
        self.assertEqual((present, basis, idx), (True, TRACK, 1))


class ParamsTest(unittest.TestCase):
    def test_env(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('OWNER_TRACK', None)
            self.assertTrue(params.owner_track())
        for v, want in (('0', False), ('off', False), ('1', True), ('true', True)):
            with mock.patch.dict(os.environ, {'OWNER_TRACK': v}):
                self.assertEqual(params.owner_track(), want)
        with mock.patch.dict(os.environ, {'OWNER_TRACK_IOU': '0.5', 'OWNER_TRACK_GAP_SEC': 'x'}):
            self.assertEqual(params.owner_track_iou(), 0.5)
            self.assertEqual(params.owner_track_gap_sec(), params.DEFAULT_OWNER_TRACK_GAP_SEC)


class ReplayTest(unittest.TestCase):
    """replay_tune 의 OWNER_TRACK 재생: 로그에 박스가 없어 person_count ≥ 1 을 '같은 자리'로 근사."""

    def frames(self):
        out = []
        for a, b, owner, persons in ((0, 10, True, 1), (10, 70, False, 1), (70, 120, False, 0)):
            out += [evaluate.Frame(a + k / FPS, owner, False, persons, 'PRESENT') for k in range((b - a) * FPS)]
        return out

    def test_replay_before_after(self):
        _, s0 = rt.replay(self.frames(), owner_track=False, **rt.DEFAULT)
        after, s1 = rt.replay(self.frames(), owner_track=True, **rt.DEFAULT)
        self.assertAlmostEqual(s0[0]['ended_at'], 10 - 1 / FPS, places=3)
        self.assertAlmostEqual(s1[0]['ended_at'], 70 - 1 / FPS, places=3)   # 사람이 떠난 시각
        self.assertEqual(after[-1].state, IDLE)                              # 떠난 뒤 자리 비움은 그대로
        self.assertEqual({f.basis for f in after[11 * FPS:70 * FPS]}, {TRACK})
        self.assertTrue(after[30 * FPS].owner)   # evaluate 의 세션 끝 보정이 '본인 있음' 기준이 되도록

    def test_logged_track_frames_are_not_faces(self):
        """새 로그(owner_basis=track)를 OWNER_TRACK=0 으로 재생하면 위치 유지 프레임은 얼굴로 치지 않는다."""
        frames = [f._replace(owner=f.owner or (10 <= f.ts < 70), basis='track' if 10 <= f.ts < 70 else '')
                  for f in self.frames()]
        _, s0 = rt.replay(frames, owner_track=False, **rt.DEFAULT)
        self.assertAlmostEqual(s0[0]['ended_at'], 10 - 1 / FPS, places=3)


class PresenceWiringTest(unittest.TestCase):
    """PresenceDetection.update → is_owner → OwnerTrack → MeasureGate (detect.py · 상주 실행기 공통 경로)."""

    def make(self, track_on=True):
        pd = object.__new__(presence.PresenceDetection)
        pd.enabled, pd.control = True, None
        pd.client = mock.Mock()
        pd.reporter = presence.SessionReporter(pd.client)
        pd.upload_posts = False
        pd.tracker = FocusTracker(absent_sec=30, confirm_frames=3)
        pd.gate = MeasureGate(pd.tracker)
        pd.track = OwnerTrack(track_on, other_frames=3)
        pd.basis, pd.others = NONE, 0
        pd.draw = mock.Mock()
        pd.font = None
        pd.username = 'me'
        return pd

    def feed(self, pd, persons, t):
        names = ['person']
        det = [(*box, 0.9, 0) for box, _, _ in persons]
        pd.face_persons = mock.Mock(return_value=persons)
        with mock.patch.object(presence.time, 'time', return_value=1_800_000_000.0 + t), \
                mock.patch.object(presence, 'cv2', create=True) as cv2:
            cv2.FONT_HERSHEY_SIMPLEX = 0
            with redirect_stdout(io.StringIO()):
                pd.update(frame=None, det=det, names=names, save_dir='x')
        return dict(pd.last)

    def test_update_logs_basis_and_keeps_session(self):
        pd = self.make()
        rows = [self.feed(pd, FACE_AT_SEAT, k / FPS) for k in range(10)]
        rows += [self.feed(pd, HEAD_DOWN, 2 + k / FPS) for k in range(300)]     # 60초 고개 숙임
        self.assertEqual(rows[0]['owner_basis'], FACE)
        self.assertEqual(rows[-1]['owner_basis'], TRACK)
        self.assertFalse(rows[-1]['owner_seen'])          # 원재료(얼굴)는 그대로 0
        self.assertEqual(rows[-1]['state'], PRESENT)
        self.assertEqual(pd.others, 0)                    # 위치로 유지한 사람은 미등록 인원이 아님
        pd.client.send_session.assert_not_called()

    def test_update_old_rule(self):
        pd = self.make(track_on=False)
        for k in range(10):
            self.feed(pd, FACE_AT_SEAT, k / FPS)
        for k in range(300):
            last = self.feed(pd, HEAD_DOWN, 2 + k / FPS)
        self.assertEqual(last['state'], IDLE)
        self.assertEqual(pd.others, 1)
        pd.client.send_session.assert_called_once()


if __name__ == '__main__':
    unittest.main()
