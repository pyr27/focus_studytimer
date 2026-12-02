"""본인 얼굴 등록 스크립트 (온디바이스 얼굴 식별용 LBPH 모델 학습).

사용법:
    python enroll_face.py --name pyr            # 웹캠(0)에서 얼굴 30장 수집 후 faces/pyr.yml 저장
    python enroll_face.py --name pyr --source 1 # 다른 카메라
    python enroll_face.py --name pyr --append   # 기존 모델에 지금 조명의 샘플을 더함 (start_focus.bat --enroll)

--append: LBPH 는 샘플별 히스토그램을 모두 보관하고 가장 가까운 샘플과의 거리로 판정하므로, update() 로 새 샘플을 더하면
낮 · 밤처럼 다른 조명의 얼굴을 함께 알아본다. 기존 모델은 faces/<이름>.yml.bak 으로 남긴다.

창이 뜨면 카메라를 정면으로 보고 조금씩 고개를 돌려 주세요. 's' 로 즉시 저장, 'q' 로 취소.
"""
import argparse
import os
import pathlib
import shutil

import cv2
import numpy as np

FACE_SIZE = (200, 200)
# 얼굴 검출용 Haar cascade: 레포에 동봉한 파일 우선, 없으면 OpenCV 내장 경로
CASCADE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'haarcascade_frontalface_default.xml')
if not os.path.exists(CASCADE):
    CASCADE = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'


def create_lbph():
    """OpenCV 4.x / 5.x 양쪽 API 지원."""
    face = cv2.face
    if hasattr(face, 'LBPHFaceRecognizer_create'):
        return face.LBPHFaceRecognizer_create()
    return face.LBPHFaceRecognizer.create()


def open_camera(source):
    """Windows 는 DirectShow(CAP_DSHOW) 로 빨리 연다 (실패하면 기본 방식)."""
    if os.name == 'nt' and isinstance(source, int):
        cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(source)


def save_model(faces, path, append=False):
    """새로 학습하거나(append=False) 기존 모델에 샘플을 더해(append=True, LBPH update) 저장 → 더한 뒤 모델 경로."""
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


def main(name, source, samples, interval, append=False):
    if not hasattr(cv2, 'face'):
        raise SystemExit('cv2.face 가 없습니다. 실행: pip uninstall -y opencv-python && pip install opencv-contrib-python')

    detector = cv2.CascadeClassifier(CASCADE)
    cap = open_camera(source)
    faces, count = [], 0
    while count < samples:
        ok, frame = cap.read()
        if not ok:
            break
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        rects = detector.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80))
        for (x, y, w, h) in rects[:1]:  # 가장 먼저 잡힌 얼굴 1개만
            faces.append(cv2.resize(gray[y:y + h, x:x + w], FACE_SIZE))
            count += 1
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
        cv2.putText(frame, f'{name}: {count}/{samples}', (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.putText(frame, 'look at camera, turn head slowly  (s: save, q: quit)', (10, frame.shape[0] - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        cv2.imshow('enroll_face', frame)
        key = cv2.waitKey(interval) & 0xFF
        if key == ord('q'):
            break
        if key == ord('s') and faces:
            break
    cap.release()

    if len(faces) < 5:
        cv2.destroyAllWindows()
        raise SystemExit(f'수집된 얼굴이 너무 적습니다 ({len(faces)}장). 조명을 밝게 하고 다시 시도하세요.')

    out = pathlib.Path(__file__).resolve().parent / 'faces'  # presence.py 가 읽는 곳 (실행 위치와 무관)
    path = out / f'{name}.yml'
    added = append and path.exists() and path.stat().st_size > 0
    save_model(faces, path, append=append)
    print(f'saved: {path} ({len(faces)} samples{" added to existing model" if added else ""})')

    # 수집한 얼굴 샘플 미리보기 + 저장 결과 화면 (3초 뒤 자동으로 닫힘)
    thumbs = [cv2.resize(f, (100, 100)) for f in faces[:10]]
    sheet = cv2.cvtColor(np.hstack(thumbs), cv2.COLOR_GRAY2BGR)
    banner = np.zeros((60, sheet.shape[1], 3), np.uint8)
    cv2.putText(banner, f'saved faces/{name}.yml  ({len(faces)} samples)  - closes in 3s', (10, 38),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    cv2.imshow('enroll_face', np.vstack([banner, sheet]))
    cv2.waitKey(3000)  # 결과 화면은 3초 뒤 자동으로 닫힘 (키를 누르면 바로)
    cv2.destroyAllWindows()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True, help='서버 계정 username')
    ap.add_argument('--source', type=int, default=0)
    ap.add_argument('--samples', type=int, default=30)
    ap.add_argument('--interval', type=int, default=400, help='샘플 간격(ms)')
    ap.add_argument('--append', action='store_true', help='기존 모델에 새 샘플을 더함 (여러 조명 함께 학습)')
    a = ap.parse_args()
    main(a.name, a.source, a.samples, a.interval, a.append)