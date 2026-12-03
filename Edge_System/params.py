"""Edge 측정 파라미터 기본값 — presence.py(실측)와 evaluate.py(보정 · 보고)가 같은 값을 쓰도록 한 곳에 둔다.
cv2 를 쓰지 않으므로 evaluate.py · 단위 테스트에서도 가져다 쓸 수 있다. 변경 이력과 이유: docs/tuning.md
"""
import os

# V6 (1차 실험 T3): 폰을 들고 볼 때 YOLO 가 'remote' 로 분류하는 경우가 많아 둘 다 폰으로 집계
DEFAULT_PHONE_CLASSES = ('cell phone', 'remote')
# V6: 딴짓 시작 기준과 해제 기준 분리 (이전: 둘 다 10초)
DEFAULT_PHONE_SEC = 5.0       # 폰이 이 시간 이상 연속 검출되면 딴짓 시작
DEFAULT_PHONE_END_SEC = 3.0   # 폰이 이 시간 동안 안 보이면 딴짓 해제
DEFAULT_PHONE_GAP_SEC = 1.0   # 이 시간 이하 미검출은 '연속'으로 본다 (YOLO 깜빡임)
# 얼굴 식별 LBPH 거리 임계값 (작을수록 엄격). 11/30 1차 실험(T3 개선 후 · T5)부터 70 으로 검증 → 기본값도 70 (docs/tuning.md)
DEFAULT_FACE_THRESHOLD = 70.0
# #15 본인 위치 유지: 본인으로 확인된 뒤 얼굴이 안 보여도(고개 숙임) 직전 본인 위치와 겹치는 person 박스가 있으면 재석
DEFAULT_OWNER_TRACK = True        # OWNER_TRACK=0 이면 예전 방식 (얼굴로만 판정)
DEFAULT_OWNER_TRACK_IOU = 0.3     # 직전 본인 박스와 IoU 가 이 값 이상이면 '같은 자리'
DEFAULT_OWNER_TRACK_GAP_SEC = 1.0  # 겹치는 박스가 이 시간 넘게 안 보이면 위치 유지 끝 (YOLO 깜빡임만 허용)


def env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def phone_classes():
    """PHONE_CLASSES='cell phone,remote' (쉼표 구분). 비어 있으면 기본값."""
    raw = os.environ.get('PHONE_CLASSES', '')
    names = tuple(n.strip() for n in raw.split(',') if n.strip())
    return names or DEFAULT_PHONE_CLASSES


def phone_sec():
    return env_float('PHONE_SEC', DEFAULT_PHONE_SEC)


def phone_end_sec():
    return env_float('PHONE_END_SEC', DEFAULT_PHONE_END_SEC)


def phone_gap_sec():
    return env_float('PHONE_GAP_SEC', DEFAULT_PHONE_GAP_SEC)


def owner_track():
    """OWNER_TRACK=0/false/off 이면 끔 (전후 비교용)."""
    raw = os.environ.get('OWNER_TRACK', '').strip().lower()
    if not raw:
        return DEFAULT_OWNER_TRACK
    return raw not in ('0', 'false', 'off', 'no')


def owner_track_iou():
    return env_float('OWNER_TRACK_IOU', DEFAULT_OWNER_TRACK_IOU)


def owner_track_gap_sec():
    return env_float('OWNER_TRACK_GAP_SEC', DEFAULT_OWNER_TRACK_GAP_SEC)


def is_phone(class_names, classes=None):
    """이번 프레임 검출 클래스 이름 중 폰으로 집계할 것이 하나라도 있는지."""
    classes = classes or phone_classes()
    return any(c in classes for c in class_names)
