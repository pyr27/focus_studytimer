"""본인 얼굴 등록 스크립트 (온디바이스 얼굴 식별용 LBPH 모델 학습).

사용법:
    python enroll_face.py --name pyr            # 웹캠(0)에서 자세별로 얼굴 30장 수집 후 faces/pyr.yml 저장
    python enroll_face.py --name pyr --source 1 # 다른 카메라
    python enroll_face.py --name pyr --append   # 기존 모델에 지금 찍은 샘플을 더함 (start_focus.bat --enroll)

#15 자세별 등록: 예전에는 30장을 몇 초 만에 찍어 정면만 학습됐다 → 고개를 조금만 숙여도 본인을 못 알아봤다.
지금은 단계(STAGES)마다 안내 문구 · 예시 설명 → 3초 카운트다운 → 0.5초 이상 간격으로 찍는다.
  정면 → 왼쪽으로 살짝 → 오른쪽으로 살짝 → 살짝 숙이기 → 공부하는 자세(책 · 화면 보기)
한 단계에서 STAGE_TIMEOUT_SEC 동안 얼굴을 못 찾으면 "이 자세에서는 얼굴을 찾지 못했어요" 안내 후 다음 단계로 넘어가고,
끝나면 단계별로 몇 장 찍혔는지 요약한다. 장수(--samples)는 단계에 나눠 배정한다.

--append: LBPH 는 샘플별 히스토그램을 모두 보관하고 가장 가까운 샘플과의 거리로 판정하므로, update() 로 새 샘플을 더하면
낮 · 밤처럼 다른 조명 · 자세의 얼굴을 함께 알아본다. 기존 모델은 faces/<이름>.yml.bak 으로 남긴다.

키: 's' 지금까지 찍은 것으로 저장 · 'n' 이 단계 건너뛰기 · 'q' 취소.
"""
import argparse
import os
import pathlib
import shutil
import time

FACE_SIZE = (200, 200)
EDGE_DIR = pathlib.Path(__file__).resolve().parent
ON_WINDOWS = os.name == 'nt'   # 테스트는 이 값을 바꿔치기한다 (os.name 을 바꾸면 pathlib 까지 Windows 로 착각)
# 얼굴 검출용 Haar cascade: 레포에 동봉한 파일 우선, 없으면 OpenCV 내장 경로
CASCADE = str(EDGE_DIR / 'haarcascade_frontalface_default.xml')
FONT_CANDIDATES = [r'C:\Windows\Fonts\malgun.ttf', '/System/Library/Fonts/AppleSDGothicNeo.ttc',
                   '/usr/share/fonts/truetype/nanum/NanumGothic.ttf']

# (키, 단계 이름, 안내 문구, 예시 설명, 영문 — 한글 폰트가 없을 때)
STAGES = [
    ('front', '정면', '카메라를 정면으로 바라봐 주세요', '모니터 위 카메라를 편하게 보는 자세', 'look straight at the camera'),
    ('left', '왼쪽으로 살짝', '고개를 왼쪽으로 살짝 돌려 주세요', '어깨는 그대로, 얼굴만 15도 정도', 'turn your head slightly left'),
    ('right', '오른쪽으로 살짝', '고개를 오른쪽으로 살짝 돌려 주세요', '어깨는 그대로, 얼굴만 15도 정도', 'turn your head slightly right'),
    ('down', '살짝 숙이기', '고개를 살짝 숙여 주세요', '턱을 조금 당겨 책상 앞쪽을 보는 정도', 'tilt your head slightly down'),
    ('study', '공부하는 자세', '평소 공부하듯 책이나 화면을 봐 주세요', '필기하거나 노트북 화면을 읽는 자세 그대로', 'study as usual (book / screen)'),
]
COUNTDOWN_SEC = 3.0        # 단계마다 준비 시간
MIN_INTERVAL_SEC = 0.5     # 한 단계 안에서도 이 간격 이상 두고 찍는다 (비슷한 사진만 쌓이지 않게)
STAGE_TIMEOUT_SEC = 8.0    # 이 시간 동안 얼굴을 못 찾으면 다음 단계로
NOTICE_SEC = 2.0           # 못 찾았다는 안내를 보여 주는 시간
NOT_FOUND = '이 자세에서는 얼굴을 찾지 못했어요'
COLORS = {'title': (0, 230, 0), 'info': (255, 255, 255), 'warn': (0, 200, 255)}   # 안내 문구 색 (BGR)


def split_samples(total, n=None):
    """장수를 단계에 나눈다 (30장 / 5단계 → 6장씩, 나머지는 앞 단계부터 1장씩)."""
    n = n or len(STAGES)
    base, extra = divmod(max(0, total), n)
    return [base + (1 if i < extra else 0) for i in range(n)]


class StagedCollector:
    """자세별 촬영 진행 (cv2 비의존 → 단위 테스트 가능). 매 프레임 step(now, face_found) → 이번 프레임을 찍을지.

    단계마다: countdown(COUNTDOWN_SEC) → capture(얼굴이 보이고 지난 촬영에서 interval 이상 지났으면 찍음)
      → 목표 장수를 채우면 다음 단계 / timeout 동안 새로 못 찍으면 notice(NOTICE_SEC) 뒤 다음 단계
    목표가 0장인 단계(--samples 가 단계 수보다 적을 때)는 건너뛴다.
    """

    def __init__(self, samples, stages=STAGES, interval=MIN_INTERVAL_SEC, countdown=COUNTDOWN_SEC,
                 timeout=STAGE_TIMEOUT_SEC, notice=NOTICE_SEC):
        self.stages = stages
        self.targets = split_samples(samples, len(stages))
        self.taken = [0] * len(stages)
        self.missed = [False] * len(stages)
        self.interval, self.countdown, self.timeout, self.notice = max(interval, MIN_INTERVAL_SEC), countdown, timeout, notice
        self.index = -1
        self.phase = 'start'
        self.phase_at = None
        self.last_shot = None

    # ------------------------------------------------------------------
    @property
    def done(self):
        return self.phase == 'done'

    @property
    def stage(self):
        return self.stages[self.index] if 0 <= self.index < len(self.stages) else None

    def _next_stage(self, now):
        self.index += 1
        while self.index < len(self.stages) and self.targets[self.index] == 0:
            self.index += 1
        if self.index >= len(self.stages):
            self.phase = 'done'
        else:
            self.phase, self.phase_at, self.last_shot = 'countdown', now, None

    def skip(self, now):
        """'n' 키: 이 단계 건너뛰기."""
        if not self.done:
            self._next_stage(now)

    def step(self, now, face_found):
        """True 면 이번 프레임의 얼굴을 저장한다."""
        if self.phase == 'start':
            self._next_stage(now)
        if self.phase == 'countdown' and now - self.phase_at >= self.countdown:
            self.phase, self.phase_at = 'capture', now
        if self.phase == 'notice' and now - self.phase_at >= self.notice:
            self._next_stage(now)
        if self.phase != 'capture':
            return False
        i = self.index
        if face_found and (self.last_shot is None or now - self.last_shot >= self.interval):
            self.taken[i] += 1
            self.last_shot = now
            if self.taken[i] >= self.targets[i]:
                self._next_stage(now)
            return True
        if now - (self.last_shot or self.phase_at) >= self.timeout:   # 새로 찍지 못한 채 timeout
            self.missed[i] = True
            self.phase, self.phase_at = 'notice', now
        return False

    # ------------------------------------------------------------------ 화면 · 요약 문구
    def remaining_countdown(self, now):
        return max(0, int(self.countdown - (now - self.phase_at) + 0.999))

    def total_taken(self):
        return sum(self.taken)

    def total_target(self):
        return sum(self.targets)

    def lines(self, now):
        """화면 안내 [(text, 'title'|'info'|'warn')] — 한국어."""
        if self.done or self.stage is None:
            return [('등록 완료', 'title')]
        _, title, guide, example, _ = self.stage
        i = self.index
        n_active = sum(1 for t in self.targets if t)
        step_no = sum(1 for k in range(i + 1) if self.targets[k])
        head = f'{step_no}/{n_active} 단계 · {title}'
        progress = f'이 단계 {self.taken[i]}/{self.targets[i]}장 · 전체 {self.total_taken()}/{self.total_target()}장'
        if self.phase == 'countdown':
            return [(head, 'title'), (guide, 'info'), (f'예: {example}', 'info'),
                    (f'{self.remaining_countdown(now)}초 뒤에 찍어요', 'warn'), (progress, 'info')]
        if self.phase == 'notice':
            return [(head, 'title'), (f'{NOT_FOUND} ({self.taken[i]}/{self.targets[i]}장) — 다음 자세로 넘어가요', 'warn'),
                    (progress, 'info')]
        return [(head, 'title'), (guide, 'info'), (f'찍는 중 · {progress}', 'info')]

    def summary(self):
        """끝날 때 단계별 장수 요약 (콘솔 · 결과 화면)."""
        out = []
        for (key, title, *_), got, want, missed in zip(self.stages, self.taken, self.targets, self.missed):
            if want == 0:
                continue
            note = f' — {NOT_FOUND}' if missed and got < want else ''
            out.append(f'{title}: {got}/{want}장{note}')
        return out


# ---------------------------------------------------------------------- OpenCV 쪽
def create_lbph():
    """OpenCV 4.x / 5.x 양쪽 API 지원."""
    import cv2
    face = cv2.face
    if hasattr(face, 'LBPHFaceRecognizer_create'):
        return face.LBPHFaceRecognizer_create()
    return face.LBPHFaceRecognizer.create()


def open_camera(source):
    """Windows 는 DirectShow(CAP_DSHOW) 로 빨리 연다 (실패하면 기본 방식)."""
    import cv2
    if ON_WINDOWS and isinstance(source, int):
        cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(source)


def save_model(faces, path, append=False):
    """새로 학습하거나(append=False) 기존 모델에 샘플을 더해(append=True, LBPH update) 저장 → 더한 뒤 모델 경로."""
    import numpy as np
    path = pathlib.Path(path)
    path.parent.mkdir(exist_ok=True)
    labels = np.zeros(len(faces), dtype=np.int32)  # label 0 = 본인
    recognizer = create_lbph()
    if append and path.exists() and path.stat().st_size > 0:
        shutil.copyfile(path, path.with_name(path.name + '.bak'))
        recognizer.read(str(path))
        recognizer.update(faces, labels)
    else:
        recognizer.train(faces, labels)
    recognizer.write(str(path))
    return path


class Painter:
    """안내 문구 그리기 — 한글 폰트(PIL)가 있으면 한국어, 없으면 영문."""
    COLORS = COLORS

    def __init__(self):
        self.font = None
        try:
            from PIL import ImageFont
            for p in FONT_CANDIDATES:
                if os.path.exists(p):
                    self.font = ImageFont.truetype(p, 24)
                    break
        except ImportError:
            pass

    def draw(self, frame, lines, collector):
        import cv2
        import numpy as np
        h = 14 + 34 * len(lines)
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, 0), (frame.shape[1], h), (0, 0, 0), -1)
        frame[:] = cv2.addWeighted(overlay, 0.55, frame, 0.45, 0)
        if self.font is None:
            stage = collector.stage
            en = stage[4] if stage else 'done'
            lines = [(f'{collector.index + 1}/{len(collector.stages)} {en}', 'title'),
                     (f'{collector.total_taken()}/{collector.total_target()}', 'info')]
            if collector.phase == 'countdown':
                lines.append((f'starting in {collector.remaining_countdown(time.monotonic())}s', 'warn'))
            elif collector.phase == 'notice':
                lines.append(('face not found in this pose - next', 'warn'))
            for i, (text, kind) in enumerate(lines):
                cv2.putText(frame, text, (10, 30 + 34 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.8, self.COLORS[kind], 2)
            return
        from PIL import Image, ImageDraw
        img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(img)
        for i, (text, kind) in enumerate(lines):
            d.text((10, 8 + 34 * i), text, font=self.font, fill=self.COLORS[kind][::-1])
        frame[:] = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        cv2.putText(frame, 's: save  n: skip  q: quit', (10, frame.shape[0] - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    (255, 255, 255), 1)


def main(name, source, samples, interval_ms, append=False):
    import cv2
    import numpy as np
    if not hasattr(cv2, 'face'):
        raise SystemExit('cv2.face 가 없습니다. 실행: pip uninstall -y opencv-python && pip install opencv-contrib-python')

    cascade = CASCADE if os.path.exists(CASCADE) else cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
    detector = cv2.CascadeClassifier(cascade)
    cap = open_camera(source)
    collector = StagedCollector(samples, interval=interval_ms / 1000.0)
    painter = Painter()
    faces, thumbs_by_stage, cancelled = [], {}, False
    while not collector.done:
        ok, frame = cap.read()
        if not ok:
            break
        now = time.monotonic()
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        rects = detector.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80))
        stage_index = collector.index
        if collector.step(now, len(rects) > 0):
            x, y, w, h = rects[0]                                # 가장 먼저 잡힌 얼굴 1개만
            face = cv2.resize(gray[y:y + h, x:x + w], FACE_SIZE)
            faces.append(face)
            thumbs_by_stage.setdefault(stage_index, face)   # 단계별 첫 사진 (결과 화면)
        for (x, y, w, h) in rects[:1]:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
        painter.draw(frame, collector.lines(now), collector)
        cv2.imshow('enroll_face', frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            cancelled = True
            break
        if key == ord('n'):
            collector.skip(now)
        if key == ord('s') and faces:
            break
    cap.release()

    summary = collector.summary()
    print('[등록] 단계별로 찍힌 얼굴:')
    for line in summary:
        print('  ' + line)
    if cancelled:
        cv2.destroyAllWindows()
        raise SystemExit('등록을 취소했어요 (저장하지 않음).')
    if len(faces) < 5:
        cv2.destroyAllWindows()
        raise SystemExit(f'수집된 얼굴이 너무 적습니다 ({len(faces)}장). 조명을 밝게 하고 다시 시도하세요.')

    path = EDGE_DIR / 'faces' / f'{name}.yml'  # presence.py 가 읽는 곳 (실행 위치와 무관)
    added = append and path.exists() and path.stat().st_size > 0
    save_model(faces, path, append=append)
    print(f'saved: {path} ({len(faces)} samples{" added to existing model" if added else ""})')

    # 결과 화면: 단계별 첫 사진 + 요약 (5초 뒤 자동으로 닫힘)
    thumbs = [cv2.resize(thumbs_by_stage[k], (120, 120)) for k in sorted(thumbs_by_stage)] or [np.zeros((120, 120), np.uint8)]
    sheet = cv2.cvtColor(np.hstack(thumbs), cv2.COLOR_GRAY2BGR)
    width = max(sheet.shape[1], 560)
    sheet = cv2.copyMakeBorder(sheet, 0, 0, 0, width - sheet.shape[1], cv2.BORDER_CONSTANT)
    banner = np.zeros((40 + 30 * len(summary), width, 3), np.uint8)
    lines = [(f'저장: faces/{name}.yml ({len(faces)}장) — 5초 뒤 닫혀요', 'title')] + [(s, 'info') for s in summary]
    if painter.font is None:
        lines = [(f'saved faces/{name}.yml ({len(faces)})', 'title')]
    result = np.vstack([banner, sheet])
    if painter.font is not None:
        from PIL import Image, ImageDraw
        img = Image.fromarray(cv2.cvtColor(result, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(img)
        for i, (text, kind) in enumerate(lines):
            d.text((10, 8 + 30 * i), text, font=painter.font, fill=Painter.COLORS[kind][::-1])
        result = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    else:
        cv2.putText(result, lines[0][0], (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    cv2.imshow('enroll_face', result)
    cv2.waitKey(5000)  # 키를 누르면 바로 닫힘
    cv2.destroyAllWindows()


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='본인 얼굴 등록 (자세별 안내)')
    ap.add_argument('--name', required=True, help='서버 계정 username')
    ap.add_argument('--source', type=int, default=0)
    ap.add_argument('--samples', type=int, default=30, help='전체 장수 (단계에 나눠 찍음)')
    ap.add_argument('--interval', type=int, default=500, help='한 단계 안 촬영 간격(ms, 최소 500)')
    ap.add_argument('--append', action='store_true', help='기존 모델에 새 샘플을 더함 (여러 조명 · 자세 함께 학습)')
    a = ap.parse_args()
    main(a.name, a.source, a.samples, a.interval, a.append)
