"""미리보기 창 (표시 전용).

- 창은 cv2.WINDOW_NORMAL | WINDOW_KEEPRATIO 로 만들어 마우스로 끌어 크기를 바꿀 수 있다 (비율 유지).
- PREVIEW_WIDTH=<px> : 시작 창 너비 (높이는 프레임 비율대로). 없으면 프레임 원래 크기.
- SHOW_PREVIEW=0    : 창을 띄우지 않고 측정만 한다.
창 크기 조절은 OpenCV 가 화면에 그릴 때만 확대/축소한다. 분석(YOLO · 얼굴 식별)에 쓰는 프레임은
그대로 넘기므로 해상도와 측정 결과는 창 크기와 무관하다.
"""
import os

import cv2

MIN_WIDTH = 160


def show_preview_enabled():
    return os.environ.get('SHOW_PREVIEW', '1') != '0'


def preview_width():
    """PREVIEW_WIDTH 환경변수 (양의 정수가 아니면 None)."""
    try:
        w = int(os.environ.get('PREVIEW_WIDTH', ''))
    except ValueError:
        return None
    return w if w > 0 else None


def initial_size(frame_w, frame_h, width=None):
    """시작 창 크기 (w, h). width 가 없으면 프레임 크기, 있으면 비율 유지해 높이 계산."""
    if not width:
        return int(frame_w), int(frame_h)
    width = max(MIN_WIDTH, int(width))
    return width, max(1, round(width * frame_h / frame_w))


class PreviewWindow:
    def __init__(self, enabled=None):
        self.enabled = show_preview_enabled() if enabled is None else enabled
        self._opened = set()
        if not self.enabled:
            print('[Preview] SHOW_PREVIEW=0 → 미리보기 창 없이 측정만')

    def show(self, name, frame):
        """frame 을 그대로 표시 (복사 · 리사이즈 안 함). 첫 호출 때 크기 조절 가능한 창을 만든다."""
        if not self.enabled:
            return
        if name not in self._opened:
            self._opened.add(name)
            cv2.namedWindow(name, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
            w, h = initial_size(frame.shape[1], frame.shape[0], preview_width())
            cv2.resizeWindow(name, w, h)
        cv2.imshow(name, frame)
        cv2.waitKey(1)
