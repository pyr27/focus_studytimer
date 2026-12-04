"""온디바이스 재석 · 딴짓 측정 상태머신 (E1 + E2).

상태
- IDLE        : 세션 없음 (등록 사용자 미인식)
- PRESENT     : 등록 사용자 재석 → 순공시간 누적
- DISTRACTED  : 재석 중 딴짓 (휴대폰 사용, E2). 딴짓 시간은 순공에서 빠진다

세션 = 등록 사용자 확인(CONFIRM_FRAMES 연속 인식)으로 시작 ~ ABSENT_SEC 이상 미인식으로 종료.
  present_sec    : 세션 시작 ~ 마지막 인식 시각 (ABSENT_SEC 미만의 짧은 미인식은 재석으로 본다)
  distracted_sec : 딴짓 구간 합
  focus_sec      : present_sec - distracted_sec  (= 순공시간)

딴짓(E2, V6 개선): 세션 중 폰(PHONE_CLASSES, 기본 'cell phone' · 'remote')이 PHONE_SEC(5초) 이상
연속 검출되면 DISTRACTED, PHONE_END_SEC(3초) 동안 미검출이면 PRESENT 복귀. 확인에 걸린 시간도 정확히 반영하도록
딴짓 구간은 '첫 검출 시각 ~ 마지막 검출 시각' 으로 소급 계산한다.
PHONE_GAP_SEC 이하의 짧은 미검출(YOLO 깜빡임)은 연속으로 본다.

얼굴 식별은 YOLO person 영역에서 Haar 로 얼굴을 찾고 enroll_face.py 로 학습한 LBPH 모델로 판정한다.
#15 본인 위치 유지(OwnerTrack, OWNER_TRACK=1 기본): 세션 중에는 얼굴을 못 찾는 프레임(고개 숙임)이어도 직전 본인 위치와
겹치는 person 박스가 있으면 본인이 있는 것으로 본다. FocusTracker 규칙 · ABSENT_SEC · PHONE_SEC 는 그대로, 입력만 보완.
전부 PC 에서 처리하고 서버로는 결과만 보낸다: 세션(POST /api/sessions/) · 상태 전이(POST /api/events/) · 게시글.

환경변수: ABSENT_SEC(30) · CONFIRM_FRAMES(3) · FACE_THRESHOLD(70, params.py) · PHONE_CLASSES(cell phone,remote)
          PHONE_SEC(5) · PHONE_END_SEC(3) · PHONE_GAP_SEC(1) · OWNER_TRACK(1) · OWNER_TRACK_IOU(0.3) · OWNER_TRACK_GAP_SEC(1)   — 기본값 · 변경 이력: params.py, docs/tuning.md
"""
import os
import pathlib
import time
import uuid
from datetime import datetime

import cv2
import numpy as np

import params
from api_client import iso, upload_posts_enabled

EDGE_DIR = pathlib.Path(__file__).resolve().parent
FACES_DIR = EDGE_DIR / 'faces'  # enroll_face.py 가 저장하는 곳 — 실행 위치(cwd)와 무관

# 얼굴 검출용 Haar cascade: 레포에 동봉한 파일 우선, 없으면 OpenCV 내장 경로
CASCADE = str(EDGE_DIR / 'haarcascade_frontalface_default.xml')
if not os.path.exists(CASCADE):
    CASCADE = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'

# 한글 오버레이용 폰트 (Windows 맑은 고딕 / macOS / Linux 순으로 탐색, 없으면 영문 표기)
FONT_CANDIDATES = [r'C:\Windows\Fonts\malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc',
                   '/usr/share/fonts/truetype/nanum/NanumGothic.ttf']

IDLE, PRESENT, DISTRACTED = 'IDLE', 'PRESENT', 'DISTRACTED'
PAUSED = 'PAUSED'  # 측정 대기 (앱 · 웹에서 측정 종료): 얼굴 식별 · 상태 판정 안 함. CSV state 에만 기록

# 색 (BGR)
GREEN, ORANGE, GRAY = (0, 200, 0), (0, 140, 255), (160, 160, 160)

# 한글 폰트가 없을 때 오버레이 영문 치환 (긴 표현 먼저)
EN = [('측정 대기 중', 'PAUSED'), ('앱에서 측정 시작을 누르면 시작해요', 'press START in the app'), ('딴짓 중', 'DISTRACTED'), ('딴짓', 'distracted'), ('재석', 'PRESENT'), ('대기', 'IDLE'),
      ('순공', 'focus'), ('집중도', 'ratio'), ('미인식', 'unseen'), ('위치로 유지', 'kept by position'), ('확인 중', 'confirming'),
      ('폰 감지', 'phone'), ('미등록 인원', 'unknown'), ('지난 세션', 'last')]


def env_float(name, default):
    return float(os.environ.get(name, default))


def create_lbph():
    """OpenCV 4.x / 5.x 양쪽 API 지원."""
    face = cv2.face
    if hasattr(face, 'LBPHFaceRecognizer_create'):
        return face.LBPHFaceRecognizer_create()
    return face.LBPHFaceRecognizer.create()


def fmt(sec):
    sec = int(sec)
    return f'{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}'


class FocusTracker:
    """프레임별 검출 결과(bool)만으로 상태와 시간을 계산한다. cv2 를 쓰지 않아 단위 테스트 가능.

    step() 은 그 프레임에 일어난 이벤트 목록을 돌려준다:
      ('session_start', {'at'}) / ('distracted_start', {'at'}) / ('distracted_end', {'at', 'sec'})
      / ('session_end', summary)
    딴짓 중에 세션이 끝나면 session_end 앞에 distracted_end 가 먼저 온다.
    """

    def __init__(self, absent_sec=30.0, confirm_frames=3, phone_sec=params.DEFAULT_PHONE_SEC,
                 phone_gap_sec=params.DEFAULT_PHONE_GAP_SEC, phone_end_sec=params.DEFAULT_PHONE_END_SEC):
        self.absent_sec = absent_sec
        self.confirm_frames = confirm_frames
        self.phone_sec = phone_sec          # 딴짓 시작: 폰 연속 검출 시간
        self.phone_end_sec = phone_end_sec  # 딴짓 해제: 폰 미검출 시간 (V6: 시작 기준과 분리)
        self.phone_gap_sec = phone_gap_sec
        self.state = IDLE
        self.since = None          # 현재 상태가 시작된 시각
        self.streak = 0            # 등록 사용자 연속 인식 프레임 수
        self.last_seen = None      # 등록 사용자 확인(seen) 마지막 시각
        self.sessions = []         # 종료된 세션 요약 목록
        self._new_session(None)

    def _new_session(self, now):
        self.started_at = now
        self.distracted = []       # 닫힌 딴짓 구간 [(start, end), ...]
        self.d_start = None        # 진행 중인 딴짓 구간 시작
        self.phone_since = None    # 휴대폰 연속 검출 시작 시각
        self.phone_last = None     # 휴대폰 마지막 검출 시각

    def phone_run(self, now):
        """진행 중인 휴대폰 연속 검출 길이(초). 끊겼으면 0."""
        if self.phone_last is None or now - self.phone_last > self.phone_gap_sec:
            return 0.0
        return self.phone_last - self.phone_since

    # ------------------------------------------------------------------
    def step(self, now, owner_raw, phone_raw=False):
        if self.since is None:
            self.since = now
        events = []
        self.streak = self.streak + 1 if owner_raw else 0
        seen = self.streak >= self.confirm_frames  # 연속 N프레임 인식돼야 '보임' (오인식 1프레임 방지)
        if seen:
            self.last_seen = now

        if self.state == IDLE:
            if seen:
                self._new_session(now)
                self.state, self.since = PRESENT, now
                events.append(('session_start', {'at': now}))
            return events

        if now - self.last_seen > self.absent_sec:  # ABSENT_SEC 이상 미인식 → 세션 종료
            return events + self._end_session(self.last_seen)

        # 휴대폰 연속 검출 추적 (세션 중에만)
        if phone_raw:
            if self.phone_last is None or now - self.phone_last > self.phone_gap_sec:
                self.phone_since = now  # 끊긴 뒤 새로 시작
            self.phone_last = now

        if self.state == PRESENT and self.phone_run(now) >= self.phone_sec:
            self.state, self.since = DISTRACTED, now
            self.d_start = self.phone_since  # 첫 검출 시각으로 소급
            events.append(('distracted_start', {'at': self.d_start}))
        elif self.state == DISTRACTED and now - self.phone_last >= self.phone_end_sec:
            self.distracted.append((self.d_start, self.phone_last))  # 마지막 검출 시각까지만 딴짓
            events.append(('distracted_end', {'at': self.phone_last, 'sec': self.phone_last - self.d_start}))
            self.d_start = None
            self.state, self.since = PRESENT, now
        return events

    def _end_session(self, end):
        events = []
        if self.d_start is not None:
            d_end = max(self.d_start, min(self.phone_last, end))
            self.distracted.append((self.d_start, d_end))
            events.append(('distracted_end', {'at': d_end, 'sec': d_end - self.d_start}))
            self.d_start = None
        summary = self._summary(end)
        self.sessions.append(summary)
        self.state, self.since = IDLE, end
        return events + [('session_end', summary)]

    def finish(self):
        """프로그램 종료 · 측정 종료 시 진행 중인 세션을 마지막 인식 시각으로 닫는다 (IDLE 이면 [])."""
        if self.state == IDLE:
            return []
        return self._end_session(self.last_seen)

    def reset_detection(self, now):
        """측정 대기 진입 · 해제 시: 연속 인식 카운트를 지우고 대기 시각을 now 부터 센다."""
        self.streak = 0
        self.since = now

    def _summary(self, end):
        start = self.started_at
        present = max(0.0, end - start)
        distracted = sum(max(0.0, min(e, end) - max(s, start)) for s, e in self.distracted)
        if self.d_start is not None:
            distracted += max(0.0, end - max(self.d_start, start))
        distracted = min(distracted, present)
        return {'started_at': start, 'ended_at': end, 'present_sec': present,
                'distracted_sec': distracted, 'focus_sec': present - distracted}

    def totals(self, now):
        """진행 중인 세션의 현재 누적값 (IDLE 이면 None)."""
        if self.state == IDLE:
            return None
        return self._summary(now)


class MeasureGate:
    """앱 · 웹 제어값(enabled)에 따라 FocusTracker 를 돌리거나 멈춘다. cv2 비의존 → 단위 테스트 가능.

    enabled=False: 진행 중 세션을 닫아(session_end 이벤트) 전송하게 하고, 이후 프레임은 무시 → 시간 누적 없음
    enabled=True : 다시 FocusTracker.step (CONFIRM_FRAMES 인식 후 새 세션)
    """

    def __init__(self, tracker):
        self.tracker = tracker
        self.paused = False

    def step(self, now, enabled, owner_raw=False, phone_raw=False):
        if not enabled:
            if self.paused:
                return []
            self.paused = True
            events = self.tracker.finish()
            self.tracker.reset_detection(now)
            return events
        if self.paused:
            self.paused = False
            self.tracker.reset_detection(now)
        return self.tracker.step(now, owner_raw, phone_raw)

FACE, TRACK, NONE = 'face', 'track', 'none'   # '본인 있음' 판정 근거 (프레임 로그 owner_basis 열)


def iou(a, b):
    """두 박스 (x1, y1, x2, y2) 의 IoU."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


class OwnerTrack:
    """#15 본인 위치 유지 — FocusTracker 에 넣는 '본인 있음(owner_raw)' 입력만 보완한다. cv2 비의존 → 단위 테스트 가능.

    - 얼굴로 본인 확인 → 있음 (근거 face), 그 person 박스를 본인 위치로 기억
    - 세션 중(active)이고 얼굴은 못 찾았지만 기억한 위치와 IoU ≥ iou_thres 인 person 박스가 있으면 → 있음 (근거 track),
      위치를 그 박스로 갱신 (천천히 움직여도 따라감)
    - 겹치는 박스가 gap_sec 넘게 없으면 위치를 잊는다 → 다시 얼굴로 확인될 때까지 없음 (사람이 떠나면 ABSENT_SEC 뒤 자리 비움 그대로)
    - 그 자리에서 얼굴이 보였는데 본인이 아니라고 other_frames(CONFIRM_FRAMES) 프레임 연속 판정 → 위치를 잊음 (본인 아님으로 전환)
    - 세션 밖(IDLE)에서는 위치 유지 없음: 세션 시작은 지금처럼 얼굴로만
    """

    def __init__(self, enabled=True, iou_thres=params.DEFAULT_OWNER_TRACK_IOU,
                 gap_sec=params.DEFAULT_OWNER_TRACK_GAP_SEC, other_frames=3):
        self.enabled = enabled
        self.iou_thres, self.gap_sec, self.other_frames = iou_thres, gap_sec, other_frames
        self.reset()

    def reset(self):
        self.box = None          # 기억한 본인 위치
        self.box_at = None       # 그 위치가 마지막으로 확인된 시각
        self.other_streak = 0    # 그 자리에서 '다른 사람' 얼굴 연속 프레임

    def update(self, now, active, persons):
        """persons: [(box, owner_face, other_face)] — person 박스마다 얼굴 판정 (본인 얼굴 있음 / 다른 사람 얼굴만 있음).
        반환: (본인 있음, 근거, 위치 유지에 쓴 박스 index 또는 None)."""
        for i, (box, owner_face, _) in enumerate(persons):
            if owner_face:
                self.box, self.box_at, self.other_streak = box, now, 0
                return True, FACE, i
        if not (self.enabled and active) or self.box is None:
            self.reset()
            return False, NONE, None
        best, best_iou = None, 0.0
        for i, (box, _, _) in enumerate(persons):
            v = iou(self.box, box)
            if v > best_iou:
                best, best_iou = i, v
        if best is None or best_iou < self.iou_thres:
            if now - self.box_at > self.gap_sec:
                self.reset()
            return False, NONE, None
        box, _, other_face = persons[best]
        if other_face:
            self.other_streak += 1
            if self.other_streak >= self.other_frames:
                self.reset()
                return False, NONE, None
            return True, TRACK, best           # 한두 프레임 오인식은 그대로 유지
        self.box, self.box_at, self.other_streak = box, now, 0
        return True, TRACK, best


def focus_ratio(t):
    return t['focus_sec'] / t['present_sec'] if t['present_sec'] > 0 else 0.0


def idle_status(measuring):
    """PUT /api/status/ 본문: 세션 밖."""
    return {'state': IDLE, 'measuring': measuring, 'session_started_at': None,
            'present_sec': 0.0, 'distracted_sec': 0.0, 'focus_sec': 0.0}


def tracker_status(tracker, now):
    """PUT /api/status/ 본문: 측정 중 (진행 중 세션이 있으면 누적 시간 포함)."""
    t = tracker.totals(now)
    if t is None:
        return idle_status(measuring=True)
    return {'state': tracker.state, 'measuring': True, 'session_started_at': iso(t['started_at']),
            'present_sec': round(t['present_sec'], 1), 'distracted_sec': round(t['distracted_sec'], 1),
            'focus_sec': round(t['focus_sec'], 1)}


class SessionReporter:
    """FocusTracker 이벤트 → 서버 API (E3). cv2 를 쓰지 않아 단위 테스트 가능.

    session_start    → POST /api/events/ present_start (새 client_uuid 발급)
    distracted_start → POST /api/events/ distracted_start
    distracted_end   → POST /api/events/ distracted_end
    session_end      → POST /api/events/ present_end + POST /api/sessions/ (client_uuid 포함)
    전송은 ApiClient 의 오프라인 큐(E4)를 거친다 → 서버가 꺼져 있어도 나중에 자동 재전송.
    """

    def __init__(self, client):
        self.client = client
        self.session_uuid = None

    def handle(self, kind, info):
        if kind == 'session_start':
            self.session_uuid = str(uuid.uuid4())
            self.client.send_event('present_start', info['at'], self.session_uuid)
        elif kind in ('distracted_start', 'distracted_end'):
            self.client.send_event(kind, info['at'], self.session_uuid)
        elif kind == 'session_end':
            s = info
            self.client.send_event('present_end', s['ended_at'], self.session_uuid)
            self.client.send_session({
                'client_uuid': self.session_uuid or str(uuid.uuid4()),
                'started_at': iso(s['started_at']), 'ended_at': iso(s['ended_at']),
                'present_sec': round(s['present_sec'], 3), 'distracted_sec': round(s['distracted_sec'], 3),
                'focus_sec': round(s['focus_sec'], 3),  # 서버가 다시 계산하지만 확인용으로 함께 보냄
            })
            self.session_uuid = None


def shutdown(pd, client, timeout=5.0):
    """Edge 종료 순서를 한 곳에서 고정한다 (atexit 콜백 순서에 기대지 않음, 12/3 세션 유실 수정):
    ① 진행 중 세션 닫기 → ② 세션 · 이벤트를 오프라인 큐에 저장 (①② = pd.close)
    → ③ 전송 시도 → ④ 큐 닫기 (③④ = client.close). ① 에서 예외가 나도 ③④ 는 한다. 두 번 불러도 안전."""
    try:
        if pd is not None:
            pd.close()
    finally:
        if client is not None:
            client.close(timeout)


class PresenceDetection:
    username = os.environ.get('BLOG_USER', 'admin')
    ABSENT_SEC = env_float('ABSENT_SEC', 30)               # 이 시간 이상 안 보이면 세션 종료
    THRESHOLD = env_float('FACE_THRESHOLD', params.DEFAULT_FACE_THRESHOLD)  # LBPH 거리: 작을수록 유사 (기본 70, 11/30 실험부터)
    CONFIRM_FRAMES = int(os.environ.get('CONFIRM_FRAMES', 3))  # 연속 N프레임 인식돼야 '재석' 확정
    PHONE_SEC = params.phone_sec()                         # 폰 연속 검출 이 시간 이상 → 딴짓 시작 (기본 5)
    PHONE_END_SEC = params.phone_end_sec()                 # 폰 미검출 이 시간 이상 → 딴짓 해제 (기본 3)
    PHONE_GAP_SEC = params.phone_gap_sec()                 # 이 시간 이하 미검출은 '연속'으로 본다 (YOLO 깜빡임)
    PHONE_CLASSES = params.phone_classes()                 # 폰으로 집계할 YOLO 클래스 (기본 cell phone, remote)
    OWNER_TRACK = params.owner_track()                     # #15 본인 위치 유지 (기본 켜짐, 0 이면 얼굴로만)

    def __init__(self, client, control=None):
        """client: api_client.ApiClient (서버가 없어도 생성은 성공한다).
        control: remote_control.RemoteControl (None 이면 항상 측정). 나중에 pd.control = ... 로 넣어도 된다."""
        self.enabled = False
        self.control = control
        self.others = 0               # 이번 프레임에서 등록 사용자가 아닌 사람 수 (침입자 판정에 사용)
        self.basis = NONE             # 이번 프레임 '본인 있음' 근거 (face / track / none)
        self.track = OwnerTrack(self.OWNER_TRACK, params.owner_track_iou(), params.owner_track_gap_sec(),
                                other_frames=self.CONFIRM_FRAMES)
        self.last = {'ts': time.time(), 'owner_seen': False, 'phone_seen': False, 'person_count': 0, 'state': IDLE,
                     'owner_basis': NONE}
        self._status = idle_status(measuring=False)  # PUT /api/status/ 본문 (프레임마다 통째로 교체 → 스레드 안전)
        model = FACES_DIR / f'{self.username}.yml'
        if not hasattr(cv2, 'face'):
            print('[Presence] disabled: cv2.face 없음 (pip install opencv-contrib-python)')
            return
        if not model.exists():
            print(f'[Presence] disabled: {model} 없음 (python enroll_face.py --name {self.username})')
            return
        self.recognizer = create_lbph()
        self.recognizer.read(str(model))
        self.detector = cv2.CascadeClassifier(CASCADE)
        self.client = client
        self.reporter = SessionReporter(client)
        self.upload_posts = upload_posts_enabled()  # 사진 게시글: 기본 꺼짐 (UPLOAD_POSTS=1)
        self.font = self._load_font()
        self.tracker = FocusTracker(self.ABSENT_SEC, self.CONFIRM_FRAMES, phone_sec=self.PHONE_SEC,
                                    phone_gap_sec=self.PHONE_GAP_SEC, phone_end_sec=self.PHONE_END_SEC)
        self.gate = MeasureGate(self.tracker)
        self.enabled = True
        # 종료 때 close() 는 atexit 이 아니라 shutdown(pd, client) 으로 직접 부른다 (큐가 닫히기 전에 세션 저장)
        print(f'[Presence] enabled for {self.username} ({model}) '
              f'(ABSENT_SEC={self.ABSENT_SEC:g}, CONFIRM_FRAMES={self.CONFIRM_FRAMES}, FACE_THRESHOLD={self.THRESHOLD:g}, '
              f'PHONE_CLASSES={",".join(self.PHONE_CLASSES)}, PHONE_SEC={self.PHONE_SEC:g}, '
              f'PHONE_END_SEC={self.PHONE_END_SEC:g}, PHONE_GAP_SEC={self.PHONE_GAP_SEC:g}, '
              f'OWNER_TRACK={int(self.OWNER_TRACK)})')

    def close(self):
        """종료 시 진행 중인 세션을 마지막 인식 시각으로 닫아 큐에 저장 (Ctrl+C 로 끝내도 세션이 남도록).
        진행 중 세션이 없으면(IDLE) 아무것도 안 하므로 두 번 불러도 안전."""
        if not self.enabled:
            return
        for kind, info in self.tracker.finish():
            self.reporter.handle(kind, info)
            if kind == 'session_end':
                print(f'[Presence] 종료 시 진행 중 세션 저장: focus_sec={info["focus_sec"]:.1f}')

    def _load_font(self):
        try:
            from PIL import ImageFont
            for path in FONT_CANDIDATES:
                if os.path.exists(path):
                    return ImageFont.truetype(path, 28)
        except ImportError:
            pass
        return None

    # ------------------------------------------------------------------
    def face_persons(self, frame, det, names):
        """person 박스마다 얼굴을 찾아 판정 → [(box, 본인 얼굴 있음, 다른 사람 얼굴만 있음)]."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        persons = []
        for *xyxy, conf, cls in det:
            if names[int(cls)] != 'person':
                continue
            x1, y1, x2, y2 = (int(v) for v in xyxy)
            roi = gray[max(0, y1):y2, max(0, x1):x2]
            if roi.size == 0:
                continue
            owner_here = other_here = False
            for (fx, fy, fw, fh) in self.detector.detectMultiScale(roi, 1.2, 5, minSize=(60, 60)):
                face = cv2.resize(roi[fy:fy + fh, fx:fx + fw], (200, 200))
                label, dist = self.recognizer.predict(face)
                owner = label == 0 and dist < self.THRESHOLD  # label 1(타인 샘플)에 더 가까우면 거리와 무관하게 타인
                color = (0, 255, 0) if owner else (0, 0, 255)
                cv2.rectangle(frame, (x1 + fx, y1 + fy), (x1 + fx + fw, y1 + fy + fh), color, 2)
                cv2.putText(frame, f'{self.username if owner else "unknown"} {dist:.0f}', (x1 + fx, y1 + fy - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                owner_here = owner_here or owner
                other_here = other_here or not owner
            persons.append(((x1, y1, x2, y2), owner_here, other_here and not owner_here))
        return persons

    def is_owner(self, frame, det, names, now=None):
        """이번 프레임 '본인 있음' 판정: 얼굴 식별 + (세션 중) 본인 위치 유지 (#15).
        반환: (얼굴로 본인 확인 — 프레임 로그 owner_seen 원재료, 본인 있음 — FocusTracker 입력).
        근거는 self.basis, 등록 사용자가 아닌 사람 수는 self.others 에 기록."""
        persons = self.face_persons(frame, det, names)
        active = self.tracker.state != IDLE
        present, self.basis, kept = self.track.update(time.time() if now is None else now, active, persons)
        face_owner = self.basis == FACE
        # 본인 얼굴이 있는 박스 · 본인 위치로 유지한 박스를 뺀 나머지 person = 미등록 인원
        self.others = sum(1 for i, (_, owner_face, _) in enumerate(persons) if not owner_face and i != kept)
        if self.basis == TRACK:
            x1, y1, x2, y2 = persons[kept][0]
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 200), 2)
            cv2.putText(frame, f'{self.username} (position)', (x1 + 6, y2 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (0, 200, 200), 2)
        return face_owner, present

    def update(self, frame, det, names, save_dir):
        """매 프레임 호출: 상태 갱신 + 오버레이. 세션 시작/종료 시 서버에 게시. 프레임 정보는 self.last 에 남긴다."""
        now = time.time()
        classes = [names[int(cls)] for *_, cls in det]
        phone_raw = params.is_phone(classes, self.PHONE_CLASSES)  # V6: 'remote' 도 폰으로 집계
        self.last = {'ts': now, 'owner_seen': False, 'phone_seen': phone_raw,
                     'person_count': classes.count('person'), 'state': IDLE, 'owner_basis': NONE}
        if not self.enabled:
            return
        if not self.measuring():
            # 측정 대기: 얼굴 식별 · 상태 판정을 하지 않는다. 진행 중 세션은 닫아서 전송 (첫 프레임에서 1회)
            for kind, info in self.gate.step(now, enabled=False):
                self.on_event(kind, info, frame, save_dir)
            self.last.update(state=PAUSED)
            self._status = idle_status(measuring=False)
            self.draw(frame, [(f'측정 대기 중 {fmt(now - self.tracker.since)}', GRAY),
                              ('앱에서 측정 시작을 누르면 시작해요', GRAY)])
            return
        face_owner, owner_raw = self.is_owner(frame, det, names, now)   # owner_raw: 얼굴 또는 위치 유지
        for kind, info in self.gate.step(now, True, owner_raw, phone_raw):
            self.on_event(kind, info, frame, save_dir)
        if self.tracker.state == IDLE:
            self.track.reset()                                      # 세션이 끝나면 위치를 잊는다
        self.last.update(owner_seen=face_owner, state=self.tracker.state, owner_basis=self.basis)
        self._status = tracker_status(self.tracker, now)
        self.draw(frame, self.overlay(now))

    def measuring(self):
        """앱 · 웹 제어값. control 이 없으면(REMOTE_CONTROL 미사용) 항상 측정."""
        return True if self.control is None else self.control.enabled

    def status_snapshot(self):
        """RemoteControl 스레드가 5초마다 PUT /api/status/ 로 보내는 값 (시간 · 상태만, 영상 없음)."""
        return dict(self._status)

    def on_event(self, kind, info, frame, save_dir):
        self.reporter.handle(kind, info)  # E3: 세션 · 이벤트 API 전송 (백그라운드)
        if kind == 'session_start':
            self.post('재석 시작', f'{self.username} 인식됨 - 세션 시작', frame, save_dir)
        elif kind == 'distracted_start':
            print(f'[Presence] 딴짓 시작 (휴대폰 {self.PHONE_SEC:g}s 이상 검출, {datetime.fromtimestamp(info["at"]):%H:%M:%S} 부터)')
        elif kind == 'distracted_end':
            print(f'[Presence] 딴짓 종료: {fmt(info["sec"])} 순공에서 차감')
        elif kind == 'session_end':
            s = info
            text = (f'{self.username} 세션 종료 - 순공 {fmt(s["focus_sec"])} · 딴짓 {fmt(s["distracted_sec"])} · '
                    f'재석 {fmt(s["present_sec"])} · 집중도 {focus_ratio(s):.0%}')
            print(f'[Presence] session: present_sec={s["present_sec"]:.1f} distracted_sec={s["distracted_sec"]:.1f} '
                  f'focus_sec={s["focus_sec"]:.1f}')
            self.post('자리 비움', text, frame, save_dir)

    def overlay(self, now):
        """오버레이 줄 목록 [(text, color)]: 상태 · 순공시간 · 집중도."""
        tr = self.tracker
        t = tr.totals(now)
        if t is None:
            text = f'대기 {fmt(now - tr.since)}'
            if 0 < tr.streak < tr.confirm_frames:
                text += f'  (확인 중 {tr.streak}/{tr.confirm_frames})'
            if tr.sessions:
                text += f'  지난 세션 순공 {fmt(tr.sessions[-1]["focus_sec"])}'
            lines = [(text, GRAY)]
        else:
            head, color = ('딴짓 중', ORANGE) if tr.state == DISTRACTED else ('재석', GREEN)
            text = f'{head} · 순공 {fmt(t["focus_sec"])} · 집중도 {focus_ratio(t):.0%}'
            away_for = now - tr.last_seen
            if away_for > 2:
                text += f'  (미인식 {int(away_for)}s)'
            elif self.basis == TRACK:
                text += '  (위치로 유지)'
            run = tr.phone_run(now)
            if tr.state == PRESENT and run > 0:
                text += f'  (폰 감지 {int(run)}/{tr.phone_sec:g}s)'
            lines = [(text, color)]
            if tr.state == DISTRACTED or t['distracted_sec'] > 0:
                lines.append((f'딴짓 {fmt(t["distracted_sec"])}', ORANGE))
        if self.others:
            lines[0] = (lines[0][0] + f'  / 미등록 인원 {self.others}', lines[0][1])
        return lines

    def owner_only(self):
        """등록 사용자만 있고 미등록 인원이 없는 프레임이면 True → 침입자 판정에서 person 제외."""
        return self.enabled and self.tracker.state != IDLE and self.others == 0

    def draw(self, frame, lines):
        if self.font is None:  # 한글 폰트 없으면 영문
            for i, (text, color) in enumerate(lines):
                for ko, en in EN:
                    text = text.replace(ko, en)
                cv2.putText(frame, text, (10, 34 + 36 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
            return
        from PIL import Image, ImageDraw
        img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(img)
        for i, (text, color) in enumerate(lines):
            draw.text((10, 8 + 36 * i), text, font=self.font, fill=color[::-1])
        frame[:] = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)

    def post(self, title, text, frame, save_dir):
        """상태 변화 이벤트를 블로그 게시글로 등록 (changedetection.send 와 동일한 API).
        기본 꺼짐: UPLOAD_POSTS=1 일 때만 캡처 저장 + 업로드 (꺼져 있으면 사진을 디스크에도 남기지 않음)."""
        print(f'[Presence] {title}: {text}')
        if not self.upload_posts:
            return
        today = datetime.now()
        save_path = pathlib.Path(os.getcwd()) / save_dir / 'presence' / str(today.year) / str(today.month) / str(today.day)
        save_path.mkdir(parents=True, exist_ok=True)
        full_path = save_path / f'{today.hour}-{today.minute}-{today.second}-{today.microsecond}.jpg'
        cv2.imwrite(str(full_path), cv2.resize(frame, (320, 240), interpolation=cv2.INTER_AREA))
        self.client.send_post(title, text, full_path)  # 백그라운드 전송, 실패 시 경고만
