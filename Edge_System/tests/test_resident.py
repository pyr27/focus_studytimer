"""상주 실행기 테스트 — 서버 · 카메라 · cv2 없이.

- 대기 → 측정 → 대기: 측정을 켤 때만 detect.py 실행, 대기 중에는 상태 보고만 (카메라 안 염)
- detect.py 쪽 ResidentExit: 측정이 꺼지면(세션 처리 뒤) · 정지 파일이 생기면 루프 종료, 그 외에는 아무 일도 안 함
- 401 → 다시 로그인, 얼굴 미등록 → 측정을 켤 때 등록, detect.py 가 바로 죽으면 잠시 쉬고 재시도
- 자동 실행 등록 · 해제 (시작프로그램 폴더)
- ApiClient 토큰 인증 (BLOG_TOKEN) · 토큰만 있을 때 401 이면 비밀번호 로그인을 시도하지 않음
실행: cd Edge_System && python -m unittest tests/test_resident.py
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
import autostart  # noqa: E402
import focus_launcher as fl  # noqa: E402
from resident import ResidentExit  # noqa: E402

TOKEN = 'tok-resident-123456'


class FakeServer:
    """GET /api/control/ 응답을 차례로 돌려주는 대역 + PUT /api/status/ 기록."""

    def __init__(self, *controls):
        self.controls = list(controls)
        self.status = []

    def control(self, host, token):
        value = self.controls.pop(0) if self.controls else False
        if value == 'offline':
            return None, fl.OFFLINE
        if value == '401':
            return None, fl.UNAUTHORIZED
        return value, fl.OK

    def put_status(self, host, token, body):
        self.status.append(body)
        return fl.OK


class ResidentLoopTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.faces = Path(self.tmp.name)
        (self.faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
        self.runs, self.sleeps, self.out = [], [], []

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, server, run_fn=None, on_unauthorized=None, username='pyr'):
        def default_run(cmd, cwd=None, env=None, stop_file=None):
            self.runs.append((cmd, env, stop_file))
            return 0
        clock = iter(range(0, 10_000, 60))   # detect.py 가 매번 60초 돌았다고 가정
        return fl.Resident(fl.Session('http://h', username, TOKEN), run_fn=run_fn or default_run,
                           control_fn=server.control, status_fn=server.put_status, sleep_fn=self.sleeps.append,
                           clock=lambda: next(clock), wall=lambda: 1_800_000_000.0, faces_dir=self.faces,
                           out=self.out.append, on_unauthorized=on_unauthorized, base_env={'PATH': 'x'})

    def test_idle_does_not_start_detect_and_reports_waiting(self):
        server = FakeServer(False, False, False)
        r = self.make(server)
        r.run(max_steps=3)
        self.assertEqual([], self.runs)                                   # 카메라 안 염
        self.assertEqual(3, len(server.status))
        self.assertTrue(all(s['measuring'] is False and s['state'] == 'IDLE' for s in server.status))
        self.assertEqual([fl.POLL_SEC] * 3, self.sleeps)
        self.assertTrue(any('대기 중' in line for line in self.out))

    def test_idle_measure_idle_cycle(self):
        server = FakeServer(False, True, False, False, True, False)
        r = self.make(server)
        r.run(max_steps=6)
        self.assertEqual(2, len(self.runs))                               # 켤 때마다 한 번씩
        cmd, env, stop_file = self.runs[0]
        self.assertTrue(cmd[1].endswith('detect.py'))
        self.assertEqual('1', env['FOCUS_EXIT_WHEN_DISABLED'])           # 꺼지면 스스로 세션 닫고 종료
        self.assertEqual('1', env['REMOTE_CONTROL'])
        self.assertEqual(TOKEN, env['BLOG_TOKEN'])
        self.assertNotIn(TOKEN, ' '.join(cmd))
        self.assertEqual(str(stop_file), env['FOCUS_STOP_FILE'])
        self.assertEqual('1800000000.000', env['FOCUS_LAUNCH_TS'])
        self.assertFalse(Path(stop_file).exists())
        self.assertTrue(any('카메라를 켜는 중' in line for line in self.out))
        self.assertTrue(any('카메라를 껐어요' in line for line in self.out))

    def test_offline_keeps_waiting_without_camera(self):
        server = FakeServer('offline', 'offline', False)
        r = self.make(server)
        r.run(max_steps=3)
        self.assertEqual([], self.runs)
        self.assertEqual(1, sum('연결할 수 없어요' in line for line in self.out))   # 한 번만 안내
        self.assertTrue(any('연결 복구' in line for line in self.out))

    def test_unauthorized_relogins_or_stops(self):
        new = fl.Session('http://h', 'pyr', 'tok-new')
        server = FakeServer('401', True)
        r = self.make(server, on_unauthorized=lambda: new)
        r.run(max_steps=2)
        self.assertEqual('tok-new', self.runs[0][1]['BLOG_TOKEN'])
        server = FakeServer('401')
        self.assertEqual(1, self.make(server, on_unauthorized=lambda: None).run(max_steps=5))

    def test_face_missing_enrolls_when_measurement_starts(self):
        (self.faces / 'pyr.yml').unlink()

        def run_fn(cmd, cwd=None, env=None, stop_file=None):
            self.runs.append((cmd, env, stop_file))
            if 'enroll_face.py' in cmd[1]:
                (self.faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
            return 0
        r = self.make(FakeServer(False, True), run_fn=run_fn)
        r.run(max_steps=2)
        self.assertEqual(['enroll_face.py', 'detect.py'], [Path(c[1]).name for c, _, _ in self.runs])
        self.assertTrue(any('얼굴을 등록합니다' in line for line in self.out))

    def test_failed_enroll_waits_until_toggled(self):
        (self.faces / 'pyr.yml').unlink()
        r = self.make(FakeServer(True, True, True, False, True))
        r.run(max_steps=5)
        names = [Path(c[1]).name for c, _, _ in self.runs]
        self.assertEqual(['enroll_face.py', 'enroll_face.py'], names)    # 켜진 동안 반복하지 않고, 껐다 켜면 다시

    def test_quick_crash_backs_off(self):
        clock = iter([0, 3, 100, 103])

        def crash(cmd, cwd=None, env=None, stop_file=None):
            self.runs.append(cmd)
            return 1
        r = self.make(FakeServer(True), run_fn=crash)
        r.clock = lambda: next(clock)
        r.run(max_steps=1)
        self.assertIn(fl.RETRY_AFTER_CRASH_SEC, self.sleeps)
        self.assertTrue(any('바로 종료됐어요' in line for line in self.out))


class ResidentExitTest(unittest.TestCase):
    def control(self, enabled, received=True):
        return types.SimpleNamespace(enabled=enabled, received=received)

    def test_no_env_does_nothing(self):
        r = ResidentExit({})
        self.assertFalse(r.should_exit(self.control(False)))
        self.assertIsNone(r.first_frame(out=lambda m: None))

    def test_exit_when_disabled_after_server_value(self):
        r = ResidentExit({'FOCUS_EXIT_WHEN_DISABLED': '1'})
        self.assertFalse(r.should_exit(self.control(False, received=False)))   # 아직 서버 값을 못 받음
        self.assertFalse(r.should_exit(self.control(True)))
        self.assertTrue(r.should_exit(self.control(False)))
        self.assertEqual('disabled', r.reason)
        self.assertIn('카메라를 끕니다', r.message())

    def test_stop_file(self):
        with tempfile.TemporaryDirectory() as d:
            stop = Path(d) / 'stop'
            r = ResidentExit({'FOCUS_STOP_FILE': str(stop)})
            self.assertFalse(r.should_exit(self.control(True)))
            stop.touch()
            self.assertTrue(r.should_exit(self.control(True)))
            self.assertEqual('stop', r.reason)

    def test_first_frame_reports_once(self):
        lines = []
        r = ResidentExit({'FOCUS_LAUNCH_TS': '1000.0'})
        self.assertEqual(12.0, r.first_frame(now=1012.0, out=lines.append))
        self.assertIsNone(r.first_frame(now=1050.0, out=lines.append))
        self.assertEqual(1, len(lines))
        self.assertIn('12초', lines[0])


class AutostartTest(unittest.TestCase):
    def test_install_and_remove(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / 'Startup'
            out = []
            code = fl.main(['--install-autostart'], startup_folder=folder, out=out.append, store=fl.TokenStore(None))
            self.assertEqual(0, code)
            entry = folder / autostart.ENTRY_NAME
            text = entry.read_text(encoding='utf-8')
            self.assertIn('/min', text)                                   # 최소화로 시작
            self.assertIn(str(fl.BAT_PATH.resolve()), text)
            self.assertIn('--autostart', text)
            self.assertTrue(autostart.is_installed(folder))
            fl.main(['--remove-autostart'], startup_folder=folder, out=out.append, store=fl.TokenStore(None))
            self.assertFalse(entry.exists())
            fl.main(['--remove-autostart'], startup_folder=folder, out=out.append, store=fl.TokenStore(None))
            self.assertIn('등록된 자동 실행이 없어요', out[-1])

    def test_startup_dir(self):
        self.assertIsNone(autostart.startup_dir({}))
        path = autostart.startup_dir({'APPDATA': r'C:\Users\u\AppData\Roaming'})
        self.assertEqual('Startup', path.name)
        self.assertIn('Start Menu', str(path))

    def test_autostart_flag_runs_resident(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / 'cfg.json'
            fl.save_config({'host': 'http://h', 'username': 'pyr'}, cfg)
            faces = Path(d) / 'faces'
            faces.mkdir()
            (faces / 'pyr.yml').write_text('x', encoding='utf-8')
            store = mock.Mock(available=True)
            store.get.return_value = TOKEN
            runs = []
            fl.main(['--autostart'], config_path=cfg, faces_dir=faces, out=lambda m: None, check_modules=False,
                    # 첫 응답은 저장된 토큰 확인용 → 다음 True 에 측정, False 에 대기
                    store=store, control_fn=FakeServer(True, True, False).control, status_fn=lambda h, t, b: fl.OK,
                    sleep_fn=lambda s: None, run_fn=lambda cmd, **kw: runs.append(cmd) or 0, max_steps=2)
            self.assertEqual(1, len(runs))   # 저장된 로그인으로 비밀번호 없이 대기 → 측정 켜짐에 detect 1번


class ApiClientTokenTest(unittest.TestCase):
    def fake_requests(self, status):
        res = mock.Mock(status_code=status, text='')
        res.json.return_value = {}
        return types.SimpleNamespace(post=mock.Mock(), request=mock.Mock(return_value=res),
                                     RequestException=Exception)

    def test_uses_token_without_login(self):
        fake = self.fake_requests(200)
        with mock.patch.object(api_client, 'requests', fake), \
                mock.patch.dict(os.environ, {'BLOG_TOKEN': TOKEN}, clear=False), redirect_stdout(io.StringIO()):
            os.environ.pop('BLOG_PASS', None)
            c = api_client.ApiClient(host='http://h', username='pyr', background=False, queue_path=':memory:')
            c.request('GET', '/api/control/', '제어')
        fake.post.assert_not_called()                                     # 비밀번호 로그인 없음
        headers = fake.request.call_args.kwargs['headers']
        self.assertEqual(f'Token {TOKEN}', headers['Authorization'])
        self.assertTrue(c.token_only)

    def test_token_only_401_does_not_try_password(self):
        fake = self.fake_requests(401)
        with mock.patch.object(api_client, 'requests', fake), redirect_stdout(io.StringIO()) as buf:
            c = api_client.ApiClient(host='http://h', username='pyr', token=TOKEN, background=False,
                                     queue_path=':memory:')
            c.token_only = True
            c.request('GET', '/api/control/', '제어', quiet=True)
            c.send_event('present_start', 1_800_000_000.0, 's1')
            c.flush(now=10**12)
        fake.post.assert_not_called()
        self.assertIn('저장된 로그인이 만료됨', buf.getvalue())
        self.assertEqual(1, len(c.outbox))                                 # 이벤트는 큐에 남아 다음에 전송

    def test_password_mode_unchanged(self):
        fake = self.fake_requests(200)
        fake.post.return_value = mock.Mock(status_code=200, json=lambda: {'token': 'from-login'})
        with mock.patch.object(api_client, 'requests', fake), mock.patch.dict(os.environ, {}, clear=False), \
                redirect_stdout(io.StringIO()):
            os.environ.pop('BLOG_TOKEN', None)
            c = api_client.ApiClient(host='http://h', username='pyr', password='pw', background=False,
                                     queue_path=':memory:')
        fake.post.assert_called_once()
        self.assertEqual('from-login', c.token)
        self.assertFalse(c.token_only)


if __name__ == '__main__':
    unittest.main()
