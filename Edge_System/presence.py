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
전부 PC 에서 처리하고 서버로는 결과만 보낸다: 세션(POST /api/sessions/) · 상태 전이(POST /api/events/) · 게시글.

환경변수: ABSENT_SEC(30) · CONFIRM_FRAMES(3) · FACE_THRESHOLD(70, params.py) · PHONE_CLASSES(cell phone,remote)
          PHONE_SEC(5) · PHONE_END_SEC(3) · PHONE_GAP_SEC(1)   — 기본값 · 변경 이력: params.py, docs/tuning.md
"""
import atexit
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
      ('순공', 'focus'), ('집중도', 'ratio'), ('미인식', 'unseen'), ('확인 중', 'confirming'),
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


class PresenceDetection:
    username = os.environ.get('BLOG_USER', 'admin')
    ABSENT_SEC = env_float('ABSENT_SEC', 30)               # 이 시간 이상 안 보이면 세션 종료
    THRESHOLD = env_float('FACE_THRESHOLD', params.DEFAULT_FACE_THRESHOLD)  # LBPH 거리: 작을수록 유사 (기본 70, 11/30 실험부터)
    CONFIRM_FRAMES = int(os.environ.get('CONFIRM_FRAMES', 3))  # 연속 N프레임 인식돼야 '재석' 확정
    PHONE_SEC = params.phone_sec()                         # 폰 연속 검출 이 시간 이상 → 딴짓 시작 (기본 5)
    PHONE_END_SEC = params.phone_end_sec()                 # 폰 미검출 이 시간 이상 → 딴짓 해제 (기본 3)
    PHONE_GAP_SEC = params.phone_gap_sec()                 # 이 시간 이하 미검출은 '연속'으로 본다 (YOLO 깜빡임)
    PHONE_CLASSES = params.phone_classes()                 # 폰으로 집계할 YOLO 클래스 (기본 cell phone, remote)

    def __init__(self, client, control=None):
        """client: api_client.ApiClient (서버가 없어도 생성은 성공한다).
        control: remote_control.RemoteControl (None 이면 항상 측정). 나중에 pd.control = ... 로 넣어도 된다."""
        self.enabled = False
        self.control = control
        self.others = 0               # 이번 프레임에서 등록 사용자가 아닌 사람 수 (침입자 판정에 사용)
        self.last = {'ts': time.time(), 'owner_seen': False, 'phone_seen': False, 'person_count': 0, 'state': IDLE}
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
        atexit.register(self.close)  # ApiClient.close 보다 나중에 등록 → 먼저 실행 (세션 전송 후 flush)
        print(f'[Presence] enabled for {self.username} ({model}) '
              f'(ABSENT_SEC={self.ABSENT_SEC:g}, CONFIRM_FRAMES={self.CONFIRM_FRAMES}, FACE_THRESHOLD={self.THRESHOLD:g}, '
              f'PHONE_CLASSES={",".join(self.PHONE_CLASSES)}, PHONE_SEC={self.PHONE_SEC:g}, '
              f'PHONE_END_SEC={self.PHONE_END_SEC:g}, PHONE_GAP_SEC={self.PHONE_GAP_SEC:g})')

    def close(self):
        """종료 시 진행 중인 세션을 마지막 인식 시각으로 닫아 전송 (Ctrl+C 로 끝내도 세션이 남도록)."""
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
    def is_owner(self, frame, det, names):
        """person 박스마다 얼굴을 찾아 등록 사용자인지 판정. 등록 사용자가 아닌 사람 수는 self.others 에 기록."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        found, others = False, 0
        for *xyxy, conf, cls in det:
            if names[int(cls)] != 'person':
                continue
            x1, y1, x2, y2 = (int(v) for v in xyxy)
            roi = gray[max(0, y1):y2, max(0, x1):x2]
            if roi.size == 0:
                continue
            owner_here = False
            for (fx, fy, fw, fh) in self.detector.detectMultiScale(roi, 1.2, 5, minSize=(60, 60)):
                face = cv2.resize(roi[fy:fy + fh, fx:fx + fw], (200, 200))
                label, dist = self.recognizer.predict(face)
                owner = label == 0 and dist < self.THRESHOLD  # label 1(타인 샘플)에 더 가까우면 거리와 무관하게 타인
                color = (0, 255, 0) if owner else (0, 0, 255)
                cv2.rectangle(frame, (x1 + fx, y1 + fy), (x1 + fx + fw, y1 + fy + fh), color, 2)
                cv2.putText(frame, f'{self.username if owner else "unknown"} {dist:.0f}', (x1 + fx, y1 + fy - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                owner_here = owner_here or owner
            found = found or owner_here
            if not owner_here:
                others += 1  # 얼굴이 안 보이거나 등록 사용자가 아닌 person
        self.others = others
        return found

    def update(self, frame, det, names, save_dir):
        """매 프레임 호출: 상태 갱신 + 오버레이. 세션 시작/종료 시 서버에 게시. 프레임 정보는 self.last 에 남긴다."""
        now = time.time()
        classes = [names[int(cls)] for *_, cls in det]
        phone_raw = params.is_phone(classes, self.PHONE_CLASSES)  # V6: 'remote' 도 폰으로 집계
        self.last = {'ts': now, 'owner_seen': False, 'phone_seen': phone_raw,
                     'person_count': classes.count('person'), 'state': IDLE}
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
        owner_raw = self.is_owner(frame, det, names)
        for kind, info in self.gate.step(now, True, owner_raw, phone_raw):
            self.on_event(kind, info, frame, save_dir)
        self.last.update(owner_seen=owner_raw, state=self.tracker.state)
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
