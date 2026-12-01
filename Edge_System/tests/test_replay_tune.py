"""로그 재생 튜닝(replay_tune.py) 테스트 — 카메라 · cv2 없이 합성 로그로 실행.

- 같은 파라미터로 재생한 상태 · 세션이 실시간 FocusTracker(MeasureGate) 결과와 같다
- 측정 대기(PAUSED) 구간도 실시간과 같이 처리한다
- 파라미터를 바꾸면 결과가 달라진다 (ABSENT_SEC · CONFIRM_FRAMES · PHONE_SEC · PHONE_END_SEC)
- CSV 로 저장했다가 읽어도 같다, 채점은 evaluate 의 '얼굴+폰' 지표
실행: cd Edge_System && python -m unittest tests/test_replay_tune.py
"""
import csv
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
for _name in ('cv2', 'numpy', 'requests'):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

import evaluate  # noqa: E402
import replay_tune as rt  # noqa: E402
from presence import PAUSED, FocusTracker, MeasureGate  # noqa: E402

T0 = 1_800_000_000.0
FPS = 5


# (시작초, 끝초, owner, phone, paused)
SPANS = [
    (0, 30, True, False, False),     # 공부
    (30, 45, True, True, False),     # 폰 15초
    (45, 60, True, False, False),
    (60, 62, True, True, False),     # 짧은 폰 2초 (기본 PHONE_SEC 5 미만)
    (62, 80, True, False, False),
    (80, 105, False, False, False),  # 자리 비움 25초
    (105, 130, True, False, False),
    (130, 150, False, False, True),  # 측정 대기
    (150, 180, True, False, False),
]


def scenario():
    """SPANS → 프레임 입력 [(ts, owner, phone, paused)]. 얼굴 식별은 7프레임에 1번 빠진다."""
    frames = []
    for a, b, owner, phone, paused in SPANS:
        for k in range(int((b - a) * FPS)):
            frames.append((T0 + a + k / FPS, owner and k % 7 != 3, phone, paused))
    return frames


def run_live(inputs, absent_sec, confirm_frames, phone_sec, phone_end_sec):
    """실시간 Edge 와 같은 순서로 MeasureGate 를 돌려 프레임 로그(Frame)와 세션 요약을 만든다."""
    tracker = FocusTracker(absent_sec, confirm_frames, phone_sec=phone_sec, phone_end_sec=phone_end_sec)
    gate = MeasureGate(tracker)
    log, sessions = [], []
    for t, owner, phone, paused in inputs:
        if paused:
            events = gate.step(t, enabled=False)
            state, owner_logged = PAUSED, False
        else:
            events = gate.step(t, True, owner, phone)
            state, owner_logged = tracker.state, owner
        sessions += [info for kind, info in events if kind == 'session_end']
        log.append(evaluate.Frame(t, owner_logged, phone, 1, state))
    sessions += [info for kind, info in tracker.finish() if kind == 'session_end']
    return log, sessions


def gt_rows():
    """합성 정답 (1초마다): 자리 비움 · 측정 대기 = away, 폰 = phone, 나머지 study."""
    rows = []
    for a, b, owner, phone, paused in SPANS:
        label = 'away' if paused or not owner else ('phone' if phone else 'study')
        rows += [(T0 + t, label) for t in range(a, b)]
    return rows


class ReplayMatchesLiveTest(unittest.TestCase):
    def setUp(self):
        self.inputs = scenario()

    def check_same(self, combo):
        live, live_sessions = run_live(self.inputs, **combo)
        replayed, sessions = rt.replay(live, **combo)
        self.assertEqual([f.state for f in live], [f.state for f in replayed])
        self.assertEqual(len(live_sessions), len(sessions))
        for a, b in zip(live_sessions, sessions):
            for key in ('started_at', 'ended_at', 'present_sec', 'distracted_sec', 'focus_sec'):
                self.assertAlmostEqual(a[key], b[key], places=6, msg=key)
        self.assertEqual(1.0, rt.reproduction_rate(live, combo))

    def test_default_params(self):
        self.check_same(rt.DEFAULT)

    def test_before_v6_params(self):
        self.check_same(rt.BEFORE_V6)

    def test_other_combos(self):
        for combo in ({'absent_sec': 10.0, 'confirm_frames': 1, 'phone_sec': 2.0, 'phone_end_sec': 1.0},
                      {'absent_sec': 60.0, 'confirm_frames': 8, 'phone_sec': 10.0, 'phone_end_sec': 10.0}):
            with self.subTest(combo=combo):
                self.check_same(combo)

    def test_paused_frames_kept_and_close_session(self):
        live, _ = run_live(self.inputs, **rt.DEFAULT)
        replayed, sessions = rt.replay(live, **rt.DEFAULT)
        paused = [f for f in replayed if f.state == PAUSED]
        self.assertEqual(20 * FPS, len(paused))
        # 측정 대기 직전 세션은 대기 시작 때 닫힘 → 대기 뒤 새 세션
        self.assertTrue(any(s['ended_at'] <= T0 + 130 for s in sessions))
        self.assertTrue(any(s['started_at'] >= T0 + 150 for s in sessions))


class ParamsChangeResultTest(unittest.TestCase):
    def setUp(self):
        self.live, _ = run_live(scenario(), **rt.DEFAULT)

    def sessions(self, **change):
        return rt.replay(self.live, **dict(rt.DEFAULT, **change))[1]

    def test_absent_sec(self):
        # 25초 자리 비움: 기본 30초면 세션 유지, 10초면 세션이 끊김
        self.assertEqual(len(self.sessions()) + 1, len(self.sessions(absent_sec=10.0)))

    def test_phone_sec(self):
        short = sum(s['distracted_sec'] for s in self.sessions(phone_sec=1.0))
        default = sum(s['distracted_sec'] for s in self.sessions())
        self.assertGreater(short, default)  # 2초 폰도 딴짓으로 잡힘
        self.assertEqual(0, sum(s['distracted_sec'] for s in self.sessions(phone_sec=20.0)))

    def test_confirm_frames_delays_start(self):
        first = self.sessions()[0]['started_at']
        self.assertLess(self.sessions(confirm_frames=1)[0]['started_at'], first)

    def test_phone_end_sec_changes_live_state_not_totals(self):
        a = rt.replay(self.live, **dict(rt.DEFAULT, phone_end_sec=1.0))[0]
        b = rt.replay(self.live, **dict(rt.DEFAULT, phone_end_sec=10.0))[0]
        self.assertLess(sum(f.state == 'DISTRACTED' for f in a), sum(f.state == 'DISTRACTED' for f in b))


class CsvAndScoreTest(unittest.TestCase):
    def test_csv_roundtrip_and_score(self):
        inputs = scenario()
        live, _ = run_live(inputs, **rt.DEFAULT)
        with tempfile.TemporaryDirectory() as tmp:
            edge, gt = Path(tmp) / 'edge_x.csv', Path(tmp) / 'gt_x.csv'
            with open(edge, 'w', newline='', encoding='utf-8') as f:  # frame_logger.py 와 같은 형식
                w = csv.writer(f)
                w.writerow(['ts', 'owner_seen', 'phone_seen', 'person_count', 'state'])
                for fr in live:
                    w.writerow([f'{fr.ts:.3f}', int(fr.owner), int(fr.phone), fr.persons, fr.state])
            with open(gt, 'w', newline='', encoding='utf-8') as f:
                w = csv.writer(f)
                w.writerow(['ts', 'label'])
                w.writerows((f'{t:.3f}', lab) for t, lab in gt_rows())
            data = rt.load_experiments(tmp, [('합성', edge.name, gt.name, rt.DEFAULT)])
        self.assertEqual(1, len(data))
        self.assertEqual(1.0, rt.reproduction_rate(data[0]['frames'], rt.DEFAULT))
        r = rt.score(data[0]['frames'], data[0]['gt'], rt.DEFAULT)
        expected = evaluate.by_key(evaluate.evaluate(data[0]['frames'], data[0]['gt']), 'face_phone')
        self.assertEqual((expected['focus_pred'], expected['agree']), (r['focus_pred'], r['agree']))
        self.assertGreater(r['agree'], 0.8)  # 25초 비움은 ABSENT_SEC(30) 미만이라 세션 유지 → 공부로 집계

    def test_aggregate_and_rank(self):
        rows = [{'err': 10, 'err_pct': 5.0, 'agree': 0.9, 'lat': 2.0, 'missed': 0},
                {'err': -20, 'err_pct': -10.0, 'agree': 0.8, 'lat': None, 'missed': 1}]
        agg = rt.aggregate(rows)
        self.assertEqual((15, 7.5, 0.8, 2.0, 1), (agg['abs_err'], agg['abs_err_pct'], agg['min_agree'], agg['lat'],
                                                  agg['missed']))
        self.assertAlmostEqual(0.85, agg['agree'])
        better = dict(agg, agree=0.9)
        self.assertLess(rt.rank_key(better), rt.rank_key(agg))
        self.assertEqual(625, len(list(rt.combos())))


if __name__ == '__main__':
    unittest.main()
