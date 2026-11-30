import os
import cv2
import pathlib
from datetime import datetime

from api_client import ApiClient, upload_posts_enabled


class ChangeDetection:
    """YOLOv5 검출 결과 중 '새로 출현한 객체'만 골라 Django 서버(REST API)로 전송한다.

    공통평가 02 기능이라 기본 꺼짐: UPLOAD_POSTS=1 일 때만 캡처 사진을 게시글(/api_root/Post/)로 올린다.
    꺼져 있으면 사진을 저장하지도, 전송하지도 않는다.
    서버 주소 · 계정은 ApiClient 가 환경변수(BLOG_HOST / BLOG_USER / BLOG_PASS)로 읽는다.
    서버가 꺼져 있거나 로그인에 실패해도 예외 없이 경고만 출력하고 검출은 계속된다 (E3).
    """

    result_prev = []
    title = ''
    text = ''

    def __init__(self, names, client=None):
        self.result_prev = [0 for i in range(len(names))]
        self.client = client or ApiClient()
        self.upload_posts = upload_posts_enabled()
        print('[Edge] 사진 게시글 업로드: ' + ('켜짐 (UPLOAD_POSTS=1)' if self.upload_posts
                                          else '꺼짐 — 사진은 서버로 보내지 않음 (켜려면 UPLOAD_POSTS=1)'))

    def add(self, names, detected_current, save_dir, image):
        self.title = ''
        self.text = ''
        change_flag = 0  # 변화 감지 플래그
        i = 0
        while i < len(self.result_prev):
            if self.result_prev[i] == 0 and detected_current[i] == 1:
                change_flag = 1
                self.title = names[i]
                self.text += names[i] + ", "
            i += 1

        self.result_prev = detected_current[:]  # 객체 검출 상태 저장

        if change_flag == 1:
            self.send(save_dir, image)

    def send(self, save_dir, image):
        if not self.upload_posts:  # 기본: 사진 저장 · 게시 안 함
            return
        today = datetime.now()
        save_path = pathlib.Path(os.getcwd()) / save_dir / 'detected' / str(today.year) / str(today.month) / str(today.day)
        pathlib.Path(save_path).mkdir(parents=True, exist_ok=True)

        full_path = save_path / '{0}-{1}-{2}-{3}.jpg'.format(today.hour, today.minute, today.second, today.microsecond)

        dst = cv2.resize(image, dsize=(320, 240), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(full_path), dst)

        # 게시글 등록 (/api_root/Post/, Token 인증) — 백그라운드 전송, 실패 시 경고만
        self.client.send_post(self.title, self.text, full_path)
