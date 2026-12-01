"""Edge 실행기(focus_launcher.py) 테스트 — 서버 · 카메라 · cv2 없이 실행.

- 설정 저장 · 불러오기 (서버 주소 · 아이디만, 다음 실행 때 기본값)
- 비밀번호가 설정 파일(및 폴더의 어떤 파일)에도 남지 않음
- 얼굴 등록 여부 판단 → 없으면 enroll_face 실행
- 로그인 실패 시 한국어 안내 후 다시 입력, detect.py 실행 환경변수
실행: cd Edge_System && python -m unittest tests/test_focus_launcher.py
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import focus_launcher as fl  # noqa: E402

SECRET = 'S3cret-pw!987'


class Inputs:
    """input() 대역: 미리 정한 답을 차례로 돌려주고, 받은 프롬프트를 기록."""

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def __call__(self, prompt=''):
        self.prompts.append(prompt)
        return self.answers.pop(0)


class TmpDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = self.dir / 'launcher_config.json'
        self.faces = self.dir / 'faces'
        self.faces.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def add_face(self, name):
        (self.faces / f'{name}.yml').write_text('%YAML:1.0\nopencv_lbphfaces: {}\n', encoding='utf-8')

    def run_main(self, inputs, argv=(), login=None, faces_after_enroll=None):
        self.calls = []

        def run_fn(cmd, cwd=None, env=None):
            self.calls.append((cmd, env))
            if 'enroll_face.py' in cmd[1] and faces_after_enroll:
                self.add_face(faces_after_enroll)
            return 0

        self.out = []
        code = fl.main(list(argv), input_fn=inputs, getpass_fn=lambda prompt='': SECRET,
                       login_fn=login or (lambda h, u, p: (True, '')), run_fn=run_fn,
                       config_path=self.cfg, faces_dir=self.faces, out=self.out.append, check_modules=False)
        return code


class ConfigTest(TmpDirCase):
    def test_save_and_load_roundtrip(self):
        fl.save_config({'host': 'https://pyr.pythonanywhere.com', 'username': 'pyr'}, self.cfg)
        self.assertEqual({'host': 'https://pyr.pythonanywhere.com', 'username': 'pyr'}, fl.load_config(self.cfg))

    def test_missing_or_broken_file_gives_empty(self):
        self.assertEqual({}, fl.load_config(self.dir / 'none.json'))
        self.cfg.write_text('{not json', encoding='utf-8')
        self.assertEqual({}, fl.load_config(self.cfg))
        self.cfg.write_text('["a"]', encoding='utf-8')
        self.assertEqual({}, fl.load_config(self.cfg))

    def test_only_host_and_username_are_saved(self):
        fl.save_config({'host': 'http://127.0.0.1:8000', 'username': 'pyr', 'password': SECRET, 'token': 'abc123'},
                       self.cfg)
        text = self.cfg.read_text(encoding='utf-8')
        self.assertEqual({'host', 'username'}, set(json.loads(text)))
        self.assertNotIn(SECRET, text)
        self.assertNotIn('abc123', text)

    def test_saved_values_are_defaults_next_time(self):
        fl.save_config({'host': 'https://pyr.pythonanywhere.com', 'username': 'pyr'}, self.cfg)
        self.add_face('pyr')
        inputs = Inputs('', '')  # 엔터만 → 저장된 값 그대로
        self.assertEqual(0, self.run_main(inputs))
        self.assertIn('[https://pyr.pythonanywhere.com]', inputs.prompts[0])
        self.assertIn('[pyr]', inputs.prompts[1])
        env = self.calls[-1][1]
        self.assertEqual(('https://pyr.pythonanywhere.com', 'pyr'), (env['BLOG_HOST'], env['BLOG_USER']))

    def test_normalize_host(self):
        self.assertEqual('https://pyr.pythonanywhere.com', fl.normalize_host(' pyr.pythonanywhere.com/ '))
        self.assertEqual('http://127.0.0.1:8000', fl.normalize_host('127.0.0.1:8000'))
        self.assertEqual('http://10.0.2.2:8000', fl.normalize_host('http://10.0.2.2:8000/'))


class PasswordTest(TmpDirCase):
    def test_password_never_written_to_any_file(self):
        self.add_face('pyr')
        self.assertEqual(0, self.run_main(Inputs('127.0.0.1:8000', 'pyr')))
        self.assertTrue(self.cfg.exists())
        for f in self.dir.rglob('*'):
            if f.is_file():
                self.assertNotIn(SECRET, f.read_text(encoding='utf-8', errors='ignore'), f)
        self.assertFalse(any(SECRET in line for line in self.out))  # 화면 출력에도 없음

    def test_password_only_goes_to_detect_env(self):
        self.add_face('pyr')
        self.run_main(Inputs('127.0.0.1:8000', 'pyr'))
        cmd, env = self.calls[-1]
        self.assertTrue(cmd[1].endswith('detect.py'))
        self.assertNotIn(SECRET, ' '.join(cmd))  # 명령줄(작업 관리자에 보임)에는 넣지 않음
        self.assertEqual(SECRET, env['BLOG_PASS'])


class FaceTest(TmpDirCase):
    def test_has_face(self):
        self.assertFalse(fl.has_face('pyr', self.faces))
        (self.faces / 'pyr.yml').write_bytes(b'')  # 빈 파일 = 등록 실패
        self.assertFalse(fl.has_face('pyr', self.faces))
        self.add_face('pyr')
        self.assertTrue(fl.has_face('pyr', self.faces))
        self.assertFalse(fl.has_face('other', self.faces))
        self.assertFalse(fl.has_face('', self.faces))
        self.assertFalse(fl.has_face('../faces/pyr', self.faces))

    def test_enrolls_when_face_missing(self):
        code = self.run_main(Inputs('127.0.0.1:8000', 'newbie'), faces_after_enroll='newbie')
        self.assertEqual(0, code)
        enroll, detect = self.calls
        self.assertIn('enroll_face.py', enroll[0][1])
        self.assertEqual(['--name', 'newbie', '--source', '0'], enroll[0][2:])
        self.assertTrue(detect[0][1].endswith('detect.py'))
        self.assertTrue(any('얼굴을 등록합니다' in line for line in self.out))

    def test_skips_enroll_when_face_exists(self):
        self.add_face('pyr')
        self.run_main(Inputs('127.0.0.1:8000', 'pyr'))
        self.assertEqual(1, len(self.calls))
        self.assertTrue(self.calls[0][0][1].endswith('detect.py'))

    def test_enroll_failed_and_user_gives_up(self):
        code = self.run_main(Inputs('127.0.0.1:8000', 'newbie', 'n'))
        self.assertEqual(1, code)
        self.assertEqual(1, len(self.calls))  # enroll 만, detect 실행 안 함


class LoginAndRunTest(TmpDirCase):
    def test_login_failure_shows_reason_and_asks_again(self):
        results = [(False, '아이디 또는 비밀번호가 올바르지 않습니다.'), (True, '')]
        self.add_face('pyr')
        code = self.run_main(Inputs('127.0.0.1:8000', 'pry', '', 'pyr'), login=lambda h, u, p: results.pop(0))
        self.assertEqual(0, code)
        self.assertTrue(any('아이디 또는 비밀번호가 올바르지 않습니다' in line for line in self.out))
        self.assertEqual('pyr', fl.load_config(self.cfg)['username'])  # 성공한 값만 저장

    def test_default_starts_waiting_for_app_button(self):
        self.add_face('pyr')
        with mock.patch.dict('os.environ', {'REMOTE_CONTROL': '0'}, clear=True):  # 밖의 설정과 무관하게 대기로 시작
            self.run_main(Inputs('127.0.0.1:8000', 'pyr'))
        env = self.calls[-1][1]
        self.assertEqual('1', env['REMOTE_CONTROL'])
        self.assertNotIn('LOG_FRAMES', env)
        self.assertTrue(any('앱 또는 웹에서 [측정 시작]을 누르세요' in line for line in self.out))
        self.assertEqual(['--source', '0'], self.calls[-1][0][-2:])

    def test_experiment_options(self):
        self.add_face('pyr')
        self.run_main(Inputs('127.0.0.1:8000', 'pyr'), argv=['--always-measure', '--log-frames', '--source', '1'])
        cmd, env = self.calls[-1]
        self.assertEqual(('0', '1'), (env['REMOTE_CONTROL'], env['LOG_FRAMES']))
        self.assertEqual(['--source', '1'], cmd[-2:])


def fake_requests(status=200, body=None, exc=None):
    """check_login 이 쓰는 만큼만 흉내 낸 requests 모듈.
    실제 requests 설치 여부, 다른 테스트가 sys.modules 에 넣어 둔 빈 가짜 모듈과 무관하게 동작한다."""
    class RequestException(Exception):
        pass

    class ConnectionError(RequestException):  # noqa: A001 (requests 와 같은 이름)
        pass

    class Timeout(RequestException):
        pass

    class InvalidURL(RequestException):
        pass

    mod = types.ModuleType('requests')
    mod.exceptions = types.SimpleNamespace(RequestException=RequestException, ConnectionError=ConnectionError,
                                           Timeout=Timeout, InvalidURL=InvalidURL)
    mod.RequestException, mod.ConnectionError, mod.Timeout = RequestException, ConnectionError, Timeout
    res = mock.Mock(status_code=status)
    res.json.return_value = body if body is not None else {}
    mod.post = mock.Mock(side_effect=exc(mod.exceptions) if exc else None, return_value=res)
    return mod


class CheckLoginTest(unittest.TestCase):
    def check(self, **kw):
        """가짜 requests 를 이 호출 동안만 sys.modules 에 넣고 check_login 실행 (끝나면 원래대로)."""
        with mock.patch.dict(sys.modules, {'requests': fake_requests(**kw)}):
            return fl.check_login('http://x', 'u', 'p')

    def test_messages(self):
        self.assertEqual((True, ''), self.check(status=200, body={'token': 'abc'}))
        self.assertIn('아이디 또는 비밀번호', self.check(status=400)[1])
        self.assertIn('서버에 연결할 수 없습니다', self.check(exc=lambda e: e.ConnectionError())[1])
        self.assertIn('응답이 너무 늦습니다', self.check(exc=lambda e: e.Timeout())[1])
        self.assertIn('서버 주소 형식', self.check(exc=lambda e: e.InvalidURL())[1])
        self.assertIn('서버 주소', self.check(status=404)[1])
        self.assertIn('서버 주소', self.check(status=405)[1])
        self.assertIn('서버 오류', self.check(status=502)[1])
        self.assertIn('Focus 서버의 응답이 아닙니다', self.check(status=200, body={'detail': 'html?'})[1])

    def test_sends_credentials_to_token_endpoint(self):
        fake = fake_requests(status=200, body={'token': 'abc'})
        with mock.patch.dict(sys.modules, {'requests': fake}):
            fl.check_login('http://host', 'me', 'pw', timeout=3)
        fake.post.assert_called_once_with('http://host/api-token-auth/', data={'username': 'me', 'password': 'pw'},
                                          timeout=3)


if __name__ == '__main__':
    unittest.main()
