"""#15 자세별 얼굴 등록(enroll_face.StagedCollector) 테스트 — 카메라 없이 시각 · 얼굴 검출 여부만으로.

- 단계 순서(정면 → 왼쪽 → 오른쪽 → 숙이기 → 공부 자세), 단계마다 3초 카운트다운, 0.5초 이상 간격
- 얼굴을 못 찾는 단계는 timeout 뒤 안내 후 다음 단계, 요약에 단계별 장수
- --samples 를 단계에 나눔, 진행 표시 문구
실행: cd Edge_System && python -m unittest tests/test_enroll_stages.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import enroll_face as ef  # noqa: E402

DT = 0.1   # 10 FPS


def drive(collector, face_fn, limit=200.0):
    """face_fn(stage_key, t) → 얼굴 검출 여부. 찍힌 (시각, 단계) 목록."""
    shots, i = [], 0
    while not collector.done and i * DT < limit:
        t = round(i * DT, 6)                     # 정수 틱 → 부동소수 누적 오차 없음
        key = collector.stage[0] if collector.stage else None
        if collector.step(t, face_fn(key, t)):
            shots.append((t, key))
        i += 1
    return shots


class StagedCollectorTest(unittest.TestCase):
    def test_stage_order(self):
        self.assertEqual([s[0] for s in ef.STAGES], ['front', 'left', 'right', 'down', 'study'])
        self.assertEqual([s[1] for s in ef.STAGES], ['정면', '왼쪽으로 살짝', '오른쪽으로 살짝', '살짝 숙이기', '공부하는 자세'])

    def test_split_samples(self):
        self.assertEqual(ef.split_samples(30), [6, 6, 6, 6, 6])
        self.assertEqual(ef.split_samples(8), [2, 2, 2, 1, 1])
        self.assertEqual(ef.split_samples(3), [1, 1, 1, 0, 0])

    def test_all_stages_with_countdown_and_interval(self):
        c = ef.StagedCollector(30)
        shots = drive(c, lambda key, t: True)
        self.assertTrue(c.done)
        self.assertEqual(c.taken, [6] * 5)
        self.assertEqual(len(shots), 30)
        self.assertGreaterEqual(shots[0][0], ef.COUNTDOWN_SEC - 1e-9)          # 3초 준비 뒤 첫 장
        for (a, ka), (b, kb) in zip(shots, shots[1:]):
            if ka == kb:
                self.assertGreaterEqual(b - a, ef.MIN_INTERVAL_SEC - 1e-9)       # 단계 안 0.5초 이상
            else:
                self.assertGreaterEqual(b - a, ef.COUNTDOWN_SEC - 1e-9)         # 다음 단계도 카운트다운
        self.assertEqual([k for _, k in shots[::6]], ['front', 'left', 'right', 'down', 'study'])

    def test_interval_cannot_go_below_half_second(self):
        c = ef.StagedCollector(30, interval=0.1)
        self.assertEqual(c.interval, ef.MIN_INTERVAL_SEC)
        c = ef.StagedCollector(30, interval=1.0)
        shots = drive(c, lambda key, t: True)
        same = [(b - a) for (a, ka), (b, kb) in zip(shots, shots[1:]) if ka == kb]
        self.assertTrue(all(d >= 1.0 - 1e-9 for d in same))

    def test_face_not_found_moves_on_with_notice(self):
        """'숙이기' 단계에서 얼굴을 못 찾으면 timeout → 안내 → 다음 단계, 요약에 표시."""
        c = ef.StagedCollector(30)
        notices = []
        for i in range(2000):
            if c.done:
                break
            t = round(i * DT, 6)
            key = c.stage[0] if c.stage else None
            c.step(t, key != 'down')
            if c.phase == 'notice':
                notices.append(c.lines(t)[1][0])
        self.assertTrue(c.done)
        self.assertEqual(c.taken, [6, 6, 6, 0, 6])
        self.assertEqual(c.missed, [False, False, False, True, False])
        self.assertTrue(notices and ef.NOT_FOUND in notices[0])
        summary = c.summary()
        self.assertEqual(summary[0], '정면: 6/6장')
        self.assertEqual(summary[3], f'살짝 숙이기: 0/6장 — {ef.NOT_FOUND}')

    def test_partial_stage_times_out_after_last_shot(self):
        """몇 장 찍다가 얼굴이 사라지면 마지막 촬영부터 timeout 을 센다."""
        c = ef.StagedCollector(30, timeout=4.0)   # 단계마다 6장 목표
        drive(c, lambda key, t: key != 'front' or t < 4.2)
        self.assertEqual(c.taken[0], 3)          # 3.0, 3.5, 4.0
        self.assertTrue(c.missed[0])
        self.assertTrue(c.done)

    def test_zero_target_stages_are_skipped(self):
        c = ef.StagedCollector(3)
        shots = drive(c, lambda key, t: True)
        self.assertEqual([k for _, k in shots], ['front', 'left', 'right'])
        self.assertEqual(len(c.summary()), 3)

    def test_skip_key(self):
        c = ef.StagedCollector(10)
        c.step(0.0, True)
        c.skip(0.1)
        self.assertEqual(c.stage[0], 'left')
        self.assertEqual(c.phase, 'countdown')

    def test_progress_lines(self):
        c = ef.StagedCollector(8)
        c.step(0.0, False)
        lines = [t for t, _ in c.lines(0.5)]
        self.assertEqual(lines[0], '1/5 단계 · 정면')
        self.assertIn('카메라를 정면으로', lines[1])
        self.assertTrue(lines[2].startswith('예: '))
        self.assertEqual(lines[3], '3초 뒤에 찍어요')
        self.assertEqual(lines[4], '이 단계 0/2장 · 전체 0/8장')
        for t in (3.0, 3.5):
            c.step(t, True)
        self.assertEqual(c.stage[0], 'left')
        self.assertIn('전체 2/8장', c.lines(3.6)[-1][0])


if __name__ == '__main__':
    unittest.main()
