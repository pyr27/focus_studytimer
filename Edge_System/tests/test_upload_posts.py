"""사진 게시글(/api_root/Post/) 업로드 기본 꺼짐 테스트 — 서버 · cv2 없이 실행.

기본값: 게시글 POST · 캡처 저장 없음, 세션 · 이벤트 전송은 그대로.
UPLOAD_POSTS=1: 예전처럼 캡처 저장 + 게시글 업로드.
실행: cd Edge_System && python -m unittest tests/test_upload_posts.py
"""
import io
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

EDGE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EDGE))
for _name in ('cv2', 'numpy', 'requests'):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

import api_client  # noqa: E402
import changedetection  # noqa: E402
import presence  # noqa: E402

NAMES = ['person', 'cell phone', 'book']
T0 = 1_700_000_000.0


def fake_cv2():
    return types.SimpleNamespace(imwrite=mock.Mock(return_value=True), resize=mock.Mock(return_value='small'),
                                 INTER_AREA=3)


def env(**kw):
    """UPLOAD_POSTS 를 지운(기본값) 환경 + 지정 값."""
    base = {k: v for k, v in os.environ.items() if k != 'UPLOAD_POSTS'}
    base.update(kw)
    return mock.patch.dict(os.environ, base, clear=True)


class FlagTest(unittest.TestCase):
    def test_default_off(self):
        with env():
            self.assertFalse(api_client.upload_posts_enabled())
        with env(UPLOAD_POSTS='0'):
            self.assertFalse(api_client.upload_posts_enabled())
        with env(UPLOAD_POSTS='1'):
            self.assertTrue(api_client.upload_posts_enabled())


class ChangeDetectionUploadTest(unittest.TestCase):
    def make(self, **kw):
        client = mock.Mock()
        with env(**kw), redirect_stdout(io.StringIO()) as out:
            cd = changedetection.ChangeDetection(NAMES, client)
        return cd, client, out.getvalue()

    def test_default_no_post_and_no_image_saved(self):
        cd, client, out = self.make()
        self.assertIn('꺼짐', out)
        cv2 = fake_cv2()
        with mock.patch.object(changedetection, 'cv2', cv2), tempfile.TemporaryDirectory() as tmp:
            cd.add(NAMES, [1, 1, 0], tmp, image=object())   # 새 객체 출현 → 예전엔 게시
            cd.add(NAMES, [1, 1, 1], tmp, image=object())
            self.assertEqual(list(Path(tmp).rglob('*')), [])
        client.send_post.assert_not_called()
        cv2.imwrite.assert_not_called()

    def test_upload_posts_1_posts_like_before(self):
        cd, client, out = self.make(UPLOAD_POSTS='1')
        self.assertIn('켜짐', out)
        cv2 = fake_cv2()
        with mock.patch.object(changedetection, 'cv2', cv2), tempfile.TemporaryDirectory() as tmp:
            cd.add(NAMES, [1, 0, 0], tmp, image=object())
        client.send_post.assert_called_once()
        title, text, path = client.send_post.call_args[0]
        self.assertEqual(title, 'person')
        cv2.imwrite.assert_called_once()


class PresenceUploadTest(unittest.TestCase):
    """PresenceDetection 은 cv2.face 가 필요하므로 __init__ 대신 필요한 속성만 채워 on_event 경로를 시험."""

    def make(self, **kw):
        pd = object.__new__(presence.PresenceDetection)
        pd.client = mock.Mock()
        pd.reporter = presence.SessionReporter(pd.client)
        with env(**kw):
            pd.upload_posts = api_client.upload_posts_enabled()
        return pd

    def run_session(self, pd, save_dir):
        with redirect_stdout(io.StringIO()):
            pd.on_event('session_start', {'at': T0}, frame=None, save_dir=save_dir)
            pd.on_event('session_end', {'started_at': T0, 'ended_at': T0 + 60, 'present_sec': 60.0,
                                        'distracted_sec': 0.0, 'focus_sec': 60.0}, frame=None, save_dir=save_dir)

    def test_default_no_post_but_session_and_events_sent(self):
        pd = self.make()
        cv2 = fake_cv2()
        with mock.patch.object(presence, 'cv2', cv2), tempfile.TemporaryDirectory() as tmp:
            self.run_session(pd, tmp)
            self.assertEqual(list(Path(tmp).rglob('*.jpg')), [])
        pd.client.send_post.assert_not_called()
        cv2.imwrite.assert_not_called()
        # 세션 · 이벤트 전송은 유지
        self.assertEqual([c[0][0] for c in pd.client.send_event.call_args_list], ['present_start', 'present_end'])
        pd.client.send_session.assert_called_once()

    def test_upload_posts_1_posts_like_before(self):
        pd = self.make(UPLOAD_POSTS='1')
        cv2 = fake_cv2()
        with mock.patch.object(presence, 'cv2', cv2), tempfile.TemporaryDirectory() as tmp:
            self.run_session(pd, tmp)
        self.assertEqual([c[0][0] for c in pd.client.send_post.call_args_list], ['재석 시작', '자리 비움'])
        self.assertEqual(cv2.imwrite.call_count, 2)
        pd.client.send_session.assert_called_once()


class NoPostRequestOnWireTest(unittest.TestCase):
    """HTTP 수준: 기본값으로 세션 1개를 돌려도 /api_root/Post/ 요청이 한 번도 나가지 않는다."""

    def test_no_api_root_post_request(self):
        def ok_login(*a, **kw):
            r = mock.Mock(status_code=200)
            r.json.return_value = {'token': 't'}
            return r

        fake = types.SimpleNamespace(post=mock.Mock(side_effect=ok_login),
                                     request=mock.Mock(return_value=mock.Mock(status_code=201)),
                                     RequestException=Exception)
        with env(), mock.patch.object(api_client, 'requests', fake), redirect_stdout(io.StringIO()):
            client = api_client.ApiClient(host='http://srv', background=False, queue_path=':memory:')
            pd = object.__new__(presence.PresenceDetection)
            pd.client, pd.reporter, pd.upload_posts = client, presence.SessionReporter(client), api_client.upload_posts_enabled()
            cd = changedetection.ChangeDetection(NAMES, client)
            with mock.patch.object(presence, 'cv2', fake_cv2()), mock.patch.object(changedetection, 'cv2', fake_cv2()):
                pd.on_event('session_start', {'at': T0}, None, 'x')
                cd.add(NAMES, [1, 1, 0], 'x', object())
                pd.on_event('session_end', {'started_at': T0, 'ended_at': T0 + 60, 'present_sec': 60.0,
                                            'distracted_sec': 0.0, 'focus_sec': 60.0}, None, 'x')
        urls = [c[0][1] for c in fake.request.call_args_list]
        self.assertTrue(urls, '세션 · 이벤트 요청은 나가야 함')
        self.assertFalse([u for u in urls if '/api_root/Post/' in u])
        self.assertIn('http://srv/api/sessions/', urls)
        self.assertIn('http://srv/api/events/', urls)


if __name__ == '__main__':
    unittest.main()
