"""Edge 실행기(focus_launcher.py) 테스트 — 서버 · 카메라 · cv2 · keyring 없이 실행.

- 설정 저장 · 불러오기 (서버 주소 · 아이디만, 다음 실행 때 기본값)
- 비밀번호 · 토큰이 설정 파일(및 폴더의 어떤 파일) · 화면 · 명령줄에 남지 않음 (토큰은 detect.py 환경변수로만)
- 저장된 토큰으로 바로 시작, 401 이면 지우고 다시 로그인, keyring 을 쓸 수 없으면 매번 비밀번호
- 얼굴 등록 여부 판단 → 없으면 enroll_face 실행
- 검증 실험 경로(--always-measure · --log-frames)는 예전처럼 바로 detect.py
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
from credentials import TokenStore  # noqa: E402

SECRET = 'S3cret-pw!987'
TOKEN = 'tok-9f8e7d6c5b4a3210fedcba98'


class Inputs:
    """input() 대역: 미리 정한 답을 차례로 돌려주고, 받은 프롬프트를 기록."""

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def __call__(self, prompt=''):
        self.prompts.append(prompt)
        return self.answers.pop(0)


class FakeKeyring:
    """keyring 모듈 대역 (Windows 자격 증명 관리자 흉내, 메모리에만)."""

    class WinVaultKeyring:
        pass

    def __init__(self):
        self.data = {}
        self.WinVaultKeyring.__module__ = 'keyring.backends.Windows'

    def get_keyring(self):
        return self.WinVaultKeyring()

    def get_password(self, service, key):
        return self.data.get((service, key))

    def set_password(self, service, key, value):
        self.data[(service, key)] = value

    def delete_password(self, service, key):
        if (service, key) not in self.data:
            raise KeyError(key)
        del self.data[(service, key)]


class TmpDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = self.dir / 'launcher_config.json'
        self.faces = self.dir / 'faces'
        self.faces.mkdir()
        self.keyring = FakeKeyring()
        self.store = TokenStore(self.keyring)
        self.getpass_calls = 0

    def tearDown(self):
        self.tmp.cleanup()

    def add_face(self, name):
        (self.faces / f'{name}.yml').write_text('%YAML:1.0\nopencv_lbphfaces: {}\n', encoding='utf-8')

    def getpass(self, prompt=''):
        self.getpass_calls += 1
        return SECRET

    def run_main(self, inputs, argv=('--always-measure',), token_fn=None, faces_after_enroll=None, store=None,
                 control=(True, fl.OK)):
        """기본은 검증 실험 경로(바로 detect.py) — 상주 루프는 tests/test_resident.py."""
        self.calls = []

        def run_fn(cmd, cwd=None, env=None, **kw):
            self.calls.append((cmd, env))
            if 'enroll_face.py' in cmd[1] and faces_after_enroll:
                self.add_face(faces_after_enroll)
            return 0

        self.out = []
        return fl.main(list(argv), input_fn=inputs, getpass_fn=self.getpass,
                       token_fn=token_fn or (lambda h, u, p: (TOKEN, '')), run_fn=run_fn,
                       config_path=self.cfg, faces_dir=self.faces, out=self.out.append, check_modules=False,
                       store=self.store if store is None else store, control_fn=lambda h, t: control,
                       status_fn=lambda h, t, b: fl.OK, sleep_fn=lambda s: None)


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
        fl.save_config({'host': 'http://127.0.0.1:8000', 'username': 'pyr', 'password': SECRET, 'token': TOKEN},
                       self.cfg)
        text = self.cfg.read_text(encoding='utf-8')
        self.assertEqual({'host', 'username'}, set(json.loads(text)))
        self.assertNotIn(SECRET, text)
        self.assertNotIn(TOKEN, text)

    def test_saved_values_are_defaults_next_time(self):
        fl.save_config({'host': 'https://pyr.pythonanywhere.com', 'username': 'pyr'}, self.cfg)
        self.add_face('pyr')
        inputs = Inputs('', '')  # 엔터만 → 저장된 값 그대로 (저장된 토큰은 없음)
        self.assertEqual(0, self.run_main(inputs))
        self.assertIn('[https://pyr.pythonanywhere.com]', inputs.prompts[0])
        self.assertIn('[pyr]', inputs.prompts[1])
        env = self.calls[-1][1]
        self.assertEqual(('https://pyr.pythonanywhere.com', 'pyr'), (env['BLOG_HOST'], env['BLOG_USER']))

    def test_normalize_host(self):
        self.assertEqual('https://pyr.pythonanywhere.com', fl.normalize_host(' pyr.pythonanywhere.com/ '))
        self.assertEqual('http://127.0.0.1:8000', fl.normalize_host('127.0.0.1:8000'))
        self.assertEqual('http://10.0.2.2:8000', fl.normalize_host('http://10.0.2.2:8000/'))


class SecretsTest(TmpDirCase):
    def test_password_and_token_never_written_to_any_file_or_screen(self):
        self.add_face('pyr')
        self.assertEqual(0, self.run_main(Inputs('127.0.0.1:8000', 'pyr')))
        self.assertTrue(self.cfg.exists())
        for f in self.dir.rglob('*'):
            if f.is_file():
                text = f.read_text(encoding='utf-8', errors='ignore')
                self.assertNotIn(SECRET, text, f)
                self.assertNotIn(TOKEN, text, f)
        self.assertFalse(any(SECRET in line or TOKEN in line for line in self.out))
        self.assertEqual(TOKEN, self.keyring.data[('focus-edge', 'http://127.0.0.1:8000|pyr')])  # 자격 증명 저장소에만

    def test_token_only_in_detect_env_not_command_line(self):
        self.add_face('pyr')
        self.run_main(Inputs('127.0.0.1:8000', 'pyr'))
        cmd, env = self.calls[-1]
        self.assertTrue(cmd[1].endswith('detect.py'))
        self.assertNotIn(TOKEN, ' '.join(cmd))      # 명령줄(작업 관리자에 보임)에는 넣지 않음
        self.assertEqual(TOKEN, env['BLOG_TOKEN'])
        self.assertNotIn('BLOG_PASS', env)           # 비밀번호는 넘기지 않음

    def test_inherited_blog_pass_is_removed(self):
        env = fl.build_env({'BLOG_PASS': SECRET, 'PATH': 'x'}, 'http://h', 'u', TOKEN)
        self.assertNotIn('BLOG_PASS', env)
        self.assertEqual('x', env['PATH'])


class StoredLoginTest(TmpDirCase):
    def save(self):
        fl.save_config({'host': 'http://127.0.0.1:8000', 'username': 'pyr'}, self.cfg)
        self.store.set('http://127.0.0.1:8000', 'pyr', TOKEN)
        self.add_face('pyr')

    def test_stored_token_skips_password(self):
        self.save()
        self.assertEqual(0, self.run_main(Inputs()))
        self.assertEqual(0, self.getpass_calls)
        self.assertEqual(TOKEN, self.calls[-1][1]['BLOG_TOKEN'])

    def test_rejected_token_is_deleted_and_asks_again(self):
        self.save()
        new = 'tok-new-after-401'
        self.run_main(Inputs('', ''), control=(None, fl.UNAUTHORIZED), token_fn=lambda h, u, p: (new, ''))
        self.assertEqual(1, self.getpass_calls)
        self.assertTrue(any('만료' in line for line in self.out))
        self.assertEqual(new, self.store.get('http://127.0.0.1:8000', 'pyr'))   # 새 토큰으로 바뀜
        self.assertEqual(new, self.calls[-1][1]['BLOG_TOKEN'])

    def test_offline_keeps_stored_token(self):
        self.save()
        self.run_main(Inputs(), control=(None, fl.OFFLINE))
        self.assertEqual(0, self.getpass_calls)
        self.assertEqual(TOKEN, self.store.get('http://127.0.0.1:8000', 'pyr'))

    def test_without_keyring_asks_password_every_time(self):
        no_store = TokenStore(None)
        self.assertFalse(no_store.available)
        fl.save_config({'host': 'http://127.0.0.1:8000', 'username': 'pyr'}, self.cfg)
        self.add_face('pyr')
        self.run_main(Inputs('', ''), store=no_store)
        self.run_main(Inputs('', ''), store=no_store)
        self.assertEqual(2, self.getpass_calls)
        self.assertTrue(any('keyring 없음' in line for line in self.out))

    def test_logout_deletes_token(self):
        self.save()
        self.run_main(Inputs(), argv=['--logout'])
        self.assertIsNone(self.store.get('http://127.0.0.1:8000', 'pyr'))
        self.assertTrue(any('지웠어요' in line for line in self.out))
        self.run_main(Inputs(), argv=['--logout'])
        self.assertTrue(any('지울 저장된 로그인이 없어요' in line for line in self.out))

    def test_failing_backend_counts_as_unavailable(self):
        broken = FakeKeyring()

        class Keyring:
            pass
        Keyring.__module__ = 'keyring.backends.fail'
        broken.get_keyring = lambda: Keyring()
        self.assertFalse(TokenStore(broken).available)
        self.assertFalse(TokenStore(broken).set('h', 'u', TOKEN))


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

    def test_enroll_failed_and_user_gives_up(self):
        code = self.run_main(Inputs('127.0.0.1:8000', 'newbie', 'n'))
        self.assertEqual(1, code)
        self.assertEqual(1, len(self.calls))  # enroll 만, detect 실행 안 함


class LoginAndExperimentTest(TmpDirCase):
    def test_login_failure_shows_reason_and_asks_again(self):
        results = [(None, '아이디 또는 비밀번호가 올바르지 않습니다.'), (TOKEN, '')]
        self.add_face('pyr')
        code = self.run_main(Inputs('127.0.0.1:8000', 'pry', '', 'pyr'), token_fn=lambda h, u, p: results.pop(0))
        self.assertEqual(0, code)
        self.assertTrue(any('아이디 또는 비밀번호가 올바르지 않습니다' in line for line in self.out))
        self.assertEqual('pyr', fl.load_config(self.cfg)['username'])  # 성공한 값만 저장

    def test_experiment_options_start_detect_immediately(self):
        self.add_face('pyr')
        self.run_main(Inputs('127.0.0.1:8000', 'pyr'), argv=['--always-measure', '--log-frames', '--source', '1'])
        self.assertEqual(1, len(self.calls))                     # 대기 없이 바로 detect.py
        cmd, env = self.calls[-1]
        self.assertEqual(('0', '1'), (env['REMOTE_CONTROL'], env['LOG_FRAMES']))
        self.assertEqual(['--source', '1'], cmd[-2:])
        self.assertNotIn('FOCUS_EXIT_WHEN_DISABLED', env)       # 측정이 꺼져도 스스로 끝나지 않음 (예전 그대로)
        self.assertTrue(any('측정을 바로 시작합니다' in line for line in self.out))


def fake_requests(status=200, body=None, exc=None):
    """obtain_token 이 쓰는 만큼만 흉내 낸 requests 모듈.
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
    for name in ('post', 'get', 'put'):
        setattr(mod, name, mock.Mock(side_effect=exc(mod.exceptions) if exc else None, return_value=res))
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

    def test_obtain_token_returns_token(self):
        fake = fake_requests(status=200, body={'token': 'abc'})
        with mock.patch.dict(sys.modules, {'requests': fake}):
            self.assertEqual(('abc', ''), fl.obtain_token('http://host', 'me', 'pw', timeout=3))
        fake.post.assert_called_once_with('http://host/api-token-auth/', data={'username': 'me', 'password': 'pw'},
                                          timeout=3)

    def test_get_control_and_put_status(self):
        with mock.patch.dict(sys.modules, {'requests': fake_requests(status=200, body={'enabled': True})}) as _:
            self.assertEqual((True, fl.OK, None), fl.get_control('http://h', TOKEN))
        with mock.patch.dict(sys.modules, {'requests': fake_requests(status=401)}):
            self.assertEqual((None, fl.UNAUTHORIZED, None), fl.get_control('http://h', TOKEN))
            self.assertEqual(fl.UNAUTHORIZED, fl.put_status('http://h', TOKEN, fl.idle_status()))
        with mock.patch.dict(sys.modules, {'requests': fake_requests(exc=lambda e: e.ConnectionError())}):
            self.assertEqual((None, fl.OFFLINE, None), fl.get_control('http://h', TOKEN))
            self.assertEqual(fl.OFFLINE, fl.put_status('http://h', TOKEN, fl.idle_status()))
        fake = fake_requests(status=200, body={})
        with mock.patch.dict(sys.modules, {'requests': fake}):
            self.assertEqual(fl.OK, fl.put_status('http://h', TOKEN, fl.idle_status()))
        sent = fake.put.call_args
        self.assertEqual('http://h/api/status/', sent.args[0])
        self.assertEqual({'Authorization': f'Token {TOKEN}'}, sent.kwargs['headers'])
        self.assertFalse(sent.kwargs['json']['measuring'])


if __name__ == '__main__':
    unittest.main()
