"""미리보기 창 테스트 — cv2 없이 실행 (cv2 는 가짜).

- 크기 조절 가능한 창(WINDOW_NORMAL | WINDOW_KEEPRATIO)을 한 번만 만든다
- PREVIEW_WIDTH 로 시작 크기(비율 유지), SHOW_PREVIEW=0 이면 창 없음
- 표시할 때 프레임을 바꾸거나 리사이즈하지 않는다 → 분석 해상도 · 측정 결과 불변
실행: cd Edge_System && python -m unittest tests/test_preview.py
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
if 'cv2' not in sys.modules:
    try:
        import cv2  # noqa: F401
    except ImportError:
        sys.modules['cv2'] = types.ModuleType('cv2')

import preview  # noqa: E402


class FakeFrame:
    """numpy 배열 대역: shape 만 있고, 어떤 수정도 기록한다."""

    def __init__(self, w, h):
        self.shape = (h, w, 3)
        self.touched = False

    def __setitem__(self, key, value):
        self.touched = True


def fake_cv2():
    return types.SimpleNamespace(WINDOW_NORMAL=0, WINDOW_KEEPRATIO=0, namedWindow=mock.Mock(),
                                 resizeWindow=mock.Mock(), imshow=mock.Mock(), waitKey=mock.Mock(),
                                 resize=mock.Mock())


def env(**kw):
    base = {k: v for k, v in os.environ.items() if k not in ('SHOW_PREVIEW', 'PREVIEW_WIDTH')}
    base.update(kw)
    return mock.patch.dict(os.environ, base, clear=True)


class PreviewConfigTest(unittest.TestCase):
    def test_show_preview_flag(self):
        with env():
            self.assertTrue(preview.show_preview_enabled())
        with env(SHOW_PREVIEW='0'):
            self.assertFalse(preview.show_preview_enabled())

    def test_preview_width_parsing(self):
        with env():
            self.assertIsNone(preview.preview_width())
        with env(PREVIEW_WIDTH='800'):
            self.assertEqual(preview.preview_width(), 800)
        for bad in ('abc', '0', '-5', ''):
            with env(PREVIEW_WIDTH=bad):
                self.assertIsNone(preview.preview_width())

    def test_initial_size(self):
        self.assertEqual(preview.initial_size(1280, 720), (1280, 720))
        self.assertEqual(preview.initial_size(1280, 720, 640), (640, 360))
        self.assertEqual(preview.initial_size(640, 480, 50), (160, 120))  # 너무 작으면 최소 160


class PreviewWindowTest(unittest.TestCase):
    def test_resizable_window_created_once_with_start_size(self):
        cv2 = fake_cv2()
        frame = FakeFrame(1280, 720)
        with env(PREVIEW_WIDTH='640'), mock.patch.object(preview, 'cv2', cv2):
            win = preview.PreviewWindow()
            for _ in range(3):
                win.show('0', frame)
        cv2.namedWindow.assert_called_once()
        self.assertEqual(cv2.namedWindow.call_args[0][0], '0')
        cv2.resizeWindow.assert_called_once_with('0', 640, 360)
        self.assertEqual(cv2.imshow.call_count, 3)

    def test_frame_passed_through_unchanged(self):
        cv2 = fake_cv2()
        frame = FakeFrame(1920, 1080)
        with env(PREVIEW_WIDTH='400'), mock.patch.object(preview, 'cv2', cv2):
            preview.PreviewWindow().show('cam', frame)
        self.assertIs(cv2.imshow.call_args[0][1], frame)   # 같은 객체 그대로 표시
        self.assertFalse(frame.touched)                      # 프레임 수정 없음
        self.assertEqual(frame.shape, (1080, 1920, 3))       # 분석 해상도 그대로
        cv2.resize.assert_not_called()                       # 표시용 리사이즈도 하지 않음 (창이 스케일)

    def test_show_preview_0_opens_nothing(self):
        cv2 = fake_cv2()
        with env(SHOW_PREVIEW='0'), mock.patch.object(preview, 'cv2', cv2), redirect_stdout(io.StringIO()) as out:
            win = preview.PreviewWindow()
            win.show('0', FakeFrame(640, 480))
        self.assertFalse(win.enabled)
        self.assertIn('SHOW_PREVIEW=0', out.getvalue())
        cv2.namedWindow.assert_not_called()
        cv2.imshow.assert_not_called()


if __name__ == '__main__':
    unittest.main()
