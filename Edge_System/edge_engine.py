"""상주 실행기 측정 엔진 — torch · YOLO 모델을 한 번만 불러 두고, 측정을 켤 때 카메라만 연다.

예전(측정마다 detect.py 를 새로 실행)에는 켤 때마다 Python · torch · 모델을 다시 불러 10~30초 걸렸다.
지금은 실행기가 대기하는 동안 load() 로 모델을 메모리에 두고, measure() 는
  카메라 열기(Windows: CAP_DSHOW) → 프레임마다 detect.py 와 같은 처리(letterbox → 모델 → NMS → PresenceDetection.update
  → ChangeDetection) → 측정이 꺼지면(MeasureGate 가 세션을 닫은 다음) 카메라 해제 → 대기로.
측정 판정(FocusTracker · MeasureGate)과 세션 전송(SessionReporter · ApiClient)은 detect.py 와 같은 코드를 그대로 쓴다.
검증 실험 경로(--always-measure · --log-frames, python detect.py)는 이 파일을 쓰지 않는다.

단계별 시간(감지 · 모델 · 카메라 열기 · 첫 프레임)을 로그에 남긴다.
본인 얼굴이 UNKNOWN_HINT_SEC(30초) 넘게 '모르는 얼굴'로만 잡히면 얼굴 재등록 안내를 로그와 서버 상태(hint)에 남긴다.
"""
import os
import sys
import threading
import time
from pathlib import Path

EDGE_DIR = Path(__file__).resolve().parent
ON_WINDOWS = os.name == 'nt'   # 테스트는 이 값을 바꿔치기한다 (os.name 을 바꾸면 pathlib 까지 Windows 로 착각)
UNKNOWN_HINT_SEC = 30.0
REENROLL_HINT = '얼굴을 알아보지 못하고 있어요 — 조명이 바뀌었다면 start_focus.bat --enroll 로 얼굴을 다시 등록해 보세요'
MEASURE_POLL_SEC = 2.0   # 측정 중 제어값 확인 · 상태 보고 간격


class UnknownFaceMonitor:
    """프레임마다 (얼굴 수, 그중 본인으로 판정된 수) → 본인이 안 잡히고 모르는 얼굴만 UNKNOWN_HINT_SEC 넘게 잡히면 hint.
    얼굴이 아예 안 보이는 프레임(고개 숙임 · 자리 비움)은 시간을 늘리지도 끊지도 않는다. 본인이 한 번 잡히면 초기화."""

    def __init__(self, limit=UNKNOWN_HINT_SEC):
        self.limit = limit
        self.since = None
        self.hint = ''
        self.fired = False

    def update(self, now, faces, owner_faces):
        """새로 hint 가 생기면 True (로그 1번용)."""
        if owner_faces:
            self.since, self.hint = None, ''
            self.fired = False
            return False
        if not faces:
            return False
        if self.since is None:
            self.since = now
        if not self.hint and now - self.since >= self.limit:
            self.hint = REENROLL_HINT
            if not self.fired:
                self.fired = True
                return True
        return False


class CountingRecognizer:
    """LBPH 인식기를 감싸 프레임마다 얼굴 수 · 본인으로 판정된 수를 센다 (predict 결과 · 판정 규칙은 그대로)."""

    def __init__(self, inner, threshold, counter):
        self._inner, self._threshold, self._counter = inner, threshold, counter

    def predict(self, face):
        label, dist = self._inner.predict(face)
        self._counter['n'] += 1
        self._counter['owner'] += int(label == 0 and dist < self._threshold)
        return label, dist

    def __getattr__(self, name):
        return getattr(self._inner, name)


class StepTimer:
    """측정 시작 단계별 시간 → '감지 1.2s · 모델 0.0s(미리 불러둠) · 카메라 열기 0.9s · 첫 프레임 0.3s · 합계 2.4s'."""

    def __init__(self, detect_sec=None, model_sec=0.0, preloaded=True):
        self.parts = []
        if detect_sec is not None:
            self.parts.append(('감지', max(0.0, detect_sec), ''))
        self.parts.append(('모델', model_sec, '(미리 불러둠)' if preloaded else ''))

    def add(self, name, sec):
        self.parts.append((name, sec, ''))

    @property
    def total(self):
        return sum(sec for _, sec, _ in self.parts)

    def line(self):
        body = ' · '.join(f'{name} {sec:.1f}s{note}' for name, sec, note in self.parts)
        return f'{body} · 합계 {self.total:.1f}s'


def open_camera(source, cv2_module=None):
    """웹캠 열기 — Windows 는 DirectShow(CAP_DSHOW, 이 PC 에서 0.9s · MSMF 2.2s). 실패하면 기본 방식으로 다시."""
    cv2 = cv2_module or __import__('cv2')
    src = int(source) if str(source).isdigit() else source
    if ON_WINDOWS and isinstance(src, int):
        cap = cv2.VideoCapture(src, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(src)


class MeasureEngine:
    """load() 한 번 → measure() 여러 번. 측정 중에도 대기 중에도 모델은 메모리에 그대로."""

    def __init__(self, source=0, weights=None, imgsz=640, conf_thres=0.25, iou_thres=0.45, out=print, on_loaded=None):
        self.source = source
        self.weights = Path(weights or EDGE_DIR / 'yolov5s.pt')
        self.imgsz, self.conf_thres, self.iou_thres = imgsz, conf_thres, iou_thres
        self.out = out
        self.loaded = threading.Event()
        self.load_error = None
        self.load_sec = None
        self.model = None
        self.hint = ''
        self.on_loaded = on_loaded

    # ------------------------------------------------------------------ 모델 (대기 중 미리)
    def load(self):
        """torch · YOLO 모델 불러오기 + 워밍업 (대기 중 백그라운드 스레드에서 1번)."""
        t = time.monotonic()
        try:
            if str(EDGE_DIR) not in sys.path:
                sys.path.insert(0, str(EDGE_DIR))
            import torch  # noqa: F401
            from models.common import DetectMultiBackend
            from utils.torch_utils import select_device
            self._torch = torch
            device = select_device('')
            self.model = DetectMultiBackend(self.weights, device=device)
            self.stride, self.names, self.pt = self.model.stride, self.model.names, self.model.pt
            from utils.general import check_img_size
            self.imgsz = check_img_size(self.imgsz, s=self.stride)
            self.model.warmup(imgsz=(1, 3, self.imgsz, self.imgsz))
            self.load_sec = time.monotonic() - t
            self.out(f'[엔진] 모델을 미리 불러 뒀어요 ({self.load_sec:.1f}s) — 측정을 켜면 카메라만 열어요')
        except Exception as e:  # noqa: BLE001
            self.load_error = f'{type(e).__name__}: {e}'
            self.out(f'[엔진] 모델을 불러오지 못했어요: {self.load_error}')
        finally:
            self.loaded.set()
            if self.on_loaded:
                self.on_loaded()

    def start_loading(self):
        threading.Thread(target=self.load, name='model-load', daemon=True).start()

    # ------------------------------------------------------------------ 측정 1회
    def measure(self, client, username, stop_event, detect_sec=None, on_status=None):
        """카메라 열기 → 측정이 꺼지거나 stop_event 가 설정될 때까지 → 세션 저장 · 카메라 해제. 반환: 'disabled' | 'stop' | 'error'."""
        import cv2
        import torch

        from changedetection import ChangeDetection
        from preview import PreviewWindow
        from presence import PresenceDetection
        from remote_control import RemoteControl
        from utils.augmentations import letterbox
        from utils.general import non_max_suppression, scale_boxes
        from ultralytics.utils.plotting import Annotator, colors

        waited = time.monotonic()
        self.loaded.wait()
        model_wait = time.monotonic() - waited
        if self.model is None:
            self.out(f'[측정] 모델이 없어 측정할 수 없어요: {self.load_error}')
            return 'error'
        timer = StepTimer(detect_sec, model_sec=model_wait, preloaded=model_wait < 0.5)

        PresenceDetection.username = username                    # 계정 (환경변수 대신 실행기 값)
        pd = PresenceDetection(client)                            # 측정마다 새로: 다시 등록한 얼굴 모델도 반영
        monitor = UnknownFaceMonitor()
        self.hint = ''
        if pd.enabled:
            frame_faces = {'n': 0, 'owner': 0}
            pd.recognizer = CountingRecognizer(pd.recognizer, pd.THRESHOLD, frame_faces)  # 판정 규칙은 그대로, 얼굴 수만 센다
        else:
            frame_faces = None

        def snapshot():
            body = dict(pd.status_snapshot())
            body['hint'] = self.hint
            return body
        control = RemoteControl(client, snapshot=snapshot, interval=MEASURE_POLL_SEC, initial=True, quiet=True)
        pd.control = control
        cd = ChangeDetection(self.names, client)
        preview = PreviewWindow()
        save_dir = EDGE_DIR / 'runs' / 'resident'
        save_dir.mkdir(parents=True, exist_ok=True)
        person_cls = next(i for i, n in (self.names.items() if isinstance(self.names, dict) else enumerate(self.names))
                          if n == 'person')

        t = time.monotonic()
        cap = open_camera(self.source)
        timer.add('카메라 열기', time.monotonic() - t)
        if not cap.isOpened():
            self.out('[측정] 카메라를 열 수 없어요 — 다른 프로그램이 쓰고 있지 않은지 확인하세요')
            control.stop()
            return 'error'
        result, first = 'disabled', True
        t = time.monotonic()
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    self.out('[측정] 카메라에서 영상을 받지 못했어요')
                    result = 'error'
                    break
                im = letterbox(frame, self.imgsz, stride=self.stride, auto=self.pt)[0]
                im = im.transpose((2, 0, 1))[::-1].copy()  # HWC → CHW, BGR → RGB
                im = torch.from_numpy(im).to(self.model.device).float()[None] / 255
                pred = non_max_suppression(self.model(im), self.conf_thres, self.iou_thres, None, False, max_det=1000)
                det = pred[0]
                im0 = frame
                annotator = Annotator(im0, line_width=3, example=str(self.names))
                detected = [0 for _ in range(len(self.names))]
                if len(det):
                    det[:, :4] = scale_boxes(im.shape[2:], det[:, :4], im0.shape).round()
                    for *xyxy, conf, cls in reversed(det):
                        c = int(cls)
                        detected[c] = 1
                        if preview.enabled:
                            annotator.box_label(xyxy, f'{self.names[c]} {conf:.2f}', color=colors(c, True))
                im0 = annotator.result()
                if frame_faces is not None:
                    frame_faces['n'] = frame_faces['owner'] = 0
                pd.update(im0, det, self.names, save_dir)          # 측정 판정 · 세션 (detect.py 와 같은 코드)
                if frame_faces is not None and monitor.update(time.monotonic(), frame_faces['n'], frame_faces['owner']):
                    self.out(f'[측정] {REENROLL_HINT}')
                self.hint = monitor.hint
                if pd.owner_only():
                    detected[person_cls] = 0
                cd.add(self.names, detected, save_dir, im0)
                if preview.enabled:
                    preview.show('Focus', im0)
                if first:
                    first = False
                    timer.add('첫 프레임', time.monotonic() - t)
                    self.out(f'[측정] 카메라 켜짐 — {timer.line()}')
                    if on_status:
                        on_status(timer)
                if stop_event.is_set():
                    result = 'stop'
                    break
                if control.received and not control.enabled:           # 위 update 에서 MeasureGate 가 세션을 이미 닫음
                    result = 'disabled'
                    break
        finally:
            # 진행 중 세션을 마지막 인식 시각으로 닫아 큐에 저장 — 측정 종료(이미 닫힘 → 아무것도 안 함) · 실행기 종료 ·
            # 예외 모두. 예전엔 예외 때 건너뛰어 client.close() 뒤 atexit 에서 닫힌 큐에 쓰다 세션을 잃었다 (12/3)
            pd.close()
            control.stop()
            cap.release()
            if preview.enabled:
                cv2.destroyAllWindows()
        self.out('[측정] 측정 종료 → 세션 저장 · 카메라 해제' if result == 'disabled' else
                 '[측정] 실행기 종료 → 세션 저장 · 카메라 해제' if result == 'stop' else '[측정] 측정을 멈췄어요')
        return result
