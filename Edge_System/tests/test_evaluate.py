"""evaluate.py 단위 테스트 — 합성 CSV (cv2 없이 실행 가능).

Edge 로그는 실제 presence.FocusTracker 에 시나리오를 흘려 만든다 (실시간 state 지연까지 재현).
실행: cd Edge_System && python -m unittest tests/test_evaluate.py
"""
import csv
import io
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _name in ('cv2', 'numpy', 'requests'):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

import evaluate as ev  # noqa: E402
from presence import FocusTracker  # noqa: E402

T0 = 1_700_000_000.0  # 합성 로그 기준 시각
FPS = 10
# 정답 시나리오: (시작초, 끝초, 라벨)
SCENARIO = [(0, 60, 'study'), (60, 90, 'phone'), (90, 150, 'study'), (150, 200, 'away')]


def label_at(sec):
    return next(lab for a, b, lab in SCENARIO if a <= sec < b)


def write_edge(path, end=200, phone_flicker=False):
    """시나리오대로 얼굴·폰 검출을 만들고 FocusTracker 의 실시간 state 를 기록."""
    tr = FocusTracker(absent_sec=30, confirm_frames=3)  # 폰 기준은 params 기본값 (V6: 시작 5초 · 해제 3초)
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(('ts', 'owner_seen', 'phone_seen', 'person_count', 'state'))
        for k in range(end * FPS):
            sec = k / FPS
            lab = label_at(sec)
            owner = lab != 'away'
            phone = lab == 'phone' and not (phone_flicker and k % 10 == 9)
            tr.step(T0 + sec, owner, phone)
            w.writerow((f'{T0 + sec:.3f}', int(owner), int(phone), int(owner), tr.state))


def write_gt(path, end=200):
    """gt_logger 처럼: 변경 즉시 + 1초마다 + 종료 시 1행."""
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(('ts', 'label'))
        for sec in range(end):
            w.writerow((f'{T0 + sec:.3f}', label_at(sec)))
        w.writerow((f'{T0 + end - 0.05:.3f}', label_at(end - 1)))


class EvaluateScenarioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.edge = os.path.join(cls.tmp.name, 'edge_20261128_1000.csv')
        cls.gt = os.path.join(cls.tmp.name, 'gt_20261128_1000.csv')
        write_edge(cls.edge)
        write_gt(cls.gt)
        cls.rep = ev.evaluate(ev.read_edge(cls.edge), ev.read_gt(cls.gt))
        cls.m = {m['key']: m for m in cls.rep['methods']}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_alignment(self):
        self.assertEqual(self.rep['nbins'], 199)
        self.assertAlmostEqual(self.rep['fps'], FPS, delta=0.1)
        self.assertEqual(self.rep['gt_bins'].count('study'), 120)
        self.assertEqual(self.rep['gt_bins'].count('phone'), 30)

    def test_face_phone_matches_ground_truth_after_correction(self):
        m = self.m['face_phone']
        self.assertEqual(m['focus_gt'], 120)
        self.assertLessEqual(abs(m['err']), 1)        # 세션 시작 확인 0.2초 정도만 차이
        self.assertGreater(m['agree'], 0.99)
        self.assertGreater(m['precision'], 0.95)
        self.assertGreater(m['recall'], 0.95)
        self.assertEqual((m['seg_gt'], m['seg_pred'], m['seg_precision'], m['seg_recall']), (1, 1, 1.0, 1.0))
        self.assertLessEqual(m['confusion']['away']['study'], 1)  # 30초 이탈 꼬리 보정됨

    def test_baselines(self):
        manual, face = self.m['manual'], self.m['face']
        self.assertEqual(manual['focus_pred'], 199)
        self.assertEqual(manual['err'], 79)
        self.assertIsNone(manual['precision'])
        self.assertEqual(manual['recall'], 0)
        self.assertIsNone(manual['lat_mean'])
        self.assertAlmostEqual(face['err'], 30, delta=1)  # 폰 30초가 순공으로 잡힘
        self.assertEqual(face['confusion']['phone']['study'], 30)
        self.assertAlmostEqual(face['err_pct'], 25.0, delta=1)

    def test_latency_uses_live_state(self):
        rows = {r['kind']: r for r in ev.latency_table(self.m['face_phone']['latencies'])}
        self.assertAlmostEqual(rows['study→phone']['mean'], 4.9, delta=0.3)   # PHONE_SEC(5) 확인
        self.assertAlmostEqual(rows['phone→study']['mean'], 3.0, delta=0.3)   # PHONE_END_SEC(3) 해제
        self.assertAlmostEqual(rows['study→away']['mean'], 30.0, delta=0.3)   # ABSENT_SEC
        face_rows = {r['kind'] for r in ev.latency_table(self.m['face']['latencies'])}
        self.assertEqual(face_rows, {'study→away'})  # 얼굴만: 폰 전환은 전환이 아님

    def test_phone_flicker_within_gap_still_backdated(self):
        path = os.path.join(self.tmp.name, 'edge_flicker.csv')
        write_edge(path, phone_flicker=True)
        rep = ev.evaluate(ev.read_edge(path), ev.read_gt(self.gt))
        m = next(x for x in rep['methods'] if x['key'] == 'face_phone')
        self.assertGreater(m['recall'], 0.95)

    def test_render(self):
        text = ev.render_console(self.rep, self.edge, self.gt)
        self.assertIn('얼굴+폰', text)
        self.assertIn('수동 타이머', text)
        md = ev.render_md(self.rep, self.edge, self.gt, 'x.png')
        self.assertIn('| 비교군 |', md)
        self.assertIn('![timeline](x.png)', md)
        self.assertEqual(md.count('## 혼동표'), 3)


class CorrectLabelsTest(unittest.TestCase):
    def frames(self, spec):
        """spec: [(owner, phone, state)] 0.1초 간격."""
        return [ev.Frame(k / 10, o, p, int(o), s) for k, (o, p, s) in enumerate(spec)]

    def test_session_end_tail_becomes_away(self):
        fr = self.frames([(1, 0, 'PRESENT')] * 5 + [(0, 0, 'PRESENT')] * 5 + [(0, 0, 'IDLE')] * 3)
        live, out = ev.correct_labels(fr)
        self.assertEqual(live[5:10], ['study'] * 5)
        self.assertEqual(out[5:10], ['away'] * 5)

    def test_open_session_at_log_end_untouched(self):
        fr = self.frames([(1, 0, 'PRESENT')] * 5 + [(0, 0, 'PRESENT')] * 5)
        _, out = ev.correct_labels(fr)
        self.assertEqual(out, ['study'] * 10)

    def test_distracted_backdate_and_trim(self):
        spec = ([(1, 0, 'PRESENT')] * 3 + [(1, 1, 'PRESENT')] * 4 + [(1, 1, 'DISTRACTED')] * 2
                + [(1, 0, 'DISTRACTED')] * 3 + [(1, 0, 'PRESENT')] * 2)
        _, out = ev.correct_labels(self.frames(spec))
        self.assertEqual(out, ['study'] * 3 + ['phone'] * 6 + ['study'] * 5)


class BinningTest(unittest.TestCase):
    def test_majority_and_fill(self):
        times = [0.1, 0.2, 0.3, 2.1]
        labels = ['study', 'phone', 'phone', 'away']
        self.assertEqual(ev.bin_frames(times, labels, 0.0, 3), ['phone', 'phone', 'away'])

    def test_gt_forward_fill(self):
        gt = [(0.0, 'study'), (1.3, 'phone'), (2.7, 'away')]  # 칸 중앙(0.5, 1.5, 2.5) 기준
        self.assertEqual(ev.bin_gt(gt, 0.0, 3), ['study', 'phone', 'phone'])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = self.tmp.name

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = ev.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_latest_pair_picks_overlapping_edge(self):
        write_edge(os.path.join(self.d, 'edge_20261128_1000.csv'))
        other = os.path.join(self.d, 'edge_20261128_0900.csv')  # 시간이 안 겹치는 로그
        with open(other, 'w', encoding='utf-8') as f:
            f.write('ts,owner_seen,phone_seen,person_count,state\n1.000,0,0,0,IDLE\n2.000,0,0,0,IDLE\n')
        write_gt(os.path.join(self.d, 'gt_20261128_1000.csv'))
        edge, gt = ev.find_latest_pair(self.d)
        self.assertEqual((edge.name, gt.name), ('edge_20261128_1000.csv', 'gt_20261128_1000.csv'))

    def test_main_writes_markdown(self):
        write_edge(os.path.join(self.d, 'edge_a.csv'))
        write_gt(os.path.join(self.d, 'gt_a.csv'))
        code, out, _ = self.run_main('--log-dir', self.d, '--no-plot')
        self.assertEqual(code, 0)
        self.assertIn('[비교군 요약]', out)
        mds = [n for n in os.listdir(self.d) if n.startswith('eval_') and n.endswith('.md')]
        self.assertEqual(len(mds), 1)
        with open(os.path.join(self.d, mds[0]), encoding='utf-8') as f:
            self.assertIn('## 비교군 요약', f.read())

    def test_explicit_paths_and_out_dir(self):
        e, g = os.path.join(self.d, 'e.csv'), os.path.join(self.d, 'g.csv')
        write_edge(e)
        write_gt(g)
        out_dir = os.path.join(self.d, 'results')
        code, _, _ = self.run_main(e, g, '--out-dir', out_dir, '--no-plot')
        self.assertEqual(code, 0)
        self.assertTrue(any(n.endswith('.md') for n in os.listdir(out_dir)))

    def test_missing_logs_returns_error(self):
        code, _, err = self.run_main('--log-dir', self.d, '--no-plot')
        self.assertEqual(code, 1)
        self.assertIn('edge_*.csv', err)


if __name__ == '__main__':
    unittest.main()
