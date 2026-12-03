"""상주 실행기 테스트 — 서버 · 카메라 · cv2 · torch 없이.

- 대기 → 측정 → 대기: 측정을 켤 때만 엔진이 카메라를 연다 (모델은 미리), 대기 중 2초마다 확인 · 상태 보고
- 5번 반복해도 입력을 기다리거나 멈추지 않음, 끄기 요청(정지 파일) → 바로 종료
- 401 → 다시 로그인 또는 (백그라운드) 로그인 필요 상태로 종료, 얼굴 미등록 → 측정을 켤 때 등록
- 백그라운드: 상태 파일 · --status · --stop (정상 종료 / 강제 종료), 토큰은 상태 파일 · 로그에 없음
- 자동 실행 등록 · 해제 (창 없는 .vbs, 예전 .cmd 정리), 얼굴 재인식 안내 · 단계별 시간 · 카메라 열기 방식
- ApiClient 토큰 인증 · RemoteControl 초기값(이미 확인한 enabled=true 로 바로 측정)
실행: cd Edge_System && python -m unittest tests/test_resident.py
"""
import io
import json
import os
import sys
import tempfile
import threading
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
import background  # noqa: E402
import edge_engine  # noqa: E402
import focus_launcher as fl  # noqa: E402
import params  # noqa: E402
import remote_control  # noqa: E402

TOKEN = 'tok-resident-123456'


class FakeServer:
    """GET /api/control/ 응답을 차례로 + PUT /api/status/ 기록."""

    def __init__(self, *controls):
        self.controls = list(controls)
        self.status = []

    def control(self, host, token):
        value = self.controls.pop(0) if self.controls else False
        if value == 'offline':
            return None, fl.OFFLINE, None
        if value == '401':
            return None, fl.UNAUTHORIZED, None
        return value, fl.OK, (1_800_000_000.0 if value else None)

    def put_status(self, host, token, body):
        self.status.append(body)
        return fl.OK


class FakeEngine:
    """MeasureEngine 대역: measure() 가 불린 횟수 · 인자 기록. 카메라 · torch 없음."""

    def __init__(self, results=None, hint=''):
        self.calls, self.results, self.hint = [], list(results or []), hint
        self.load_sec = 0.0

    def measure(self, client, username, stop_event, detect_sec=None, on_status=None):
        self.calls.append({'username': username, 'detect_sec': detect_sec})
        if on_status:
            timer = edge_engine.StepTimer(detect_sec)
            timer.add('카메라 열기', 0.3)
            timer.add('첫 프레임', 0.4)
            on_status(timer)
        return self.results.pop(0) if self.results else 'disabled'


class ResidentLoopTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.faces = self.dir / 'faces'
        self.faces.mkdir()
        (self.faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
        self.out, self.states, self.runs = [], [], []

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, server, engine=None, on_unauthorized=None, stop_file=None, run_fn=None):
        self.engine = engine or FakeEngine()
        r = fl.Resident(fl.Session('http://h', 'pyr', TOKEN), self.engine, mock.Mock(token=TOKEN),
                        run_fn=run_fn or (lambda cmd, **kw: self.runs.append(cmd) or 0),
                        control_fn=server.control, status_fn=server.put_status, wall=lambda: 1_800_000_002.5,
                        faces_dir=self.faces, out=self.out.append, on_unauthorized=on_unauthorized,
                        state_fn=lambda s, **kw: self.states.append((s, kw)), poll_sec=0.01, stop_file=stop_file)
        return r

    def test_poll_interval_is_two_seconds(self):
        self.assertEqual(2.0, fl.POLL_SEC)
        self.assertEqual(2.0, edge_engine.MEASURE_POLL_SEC)

    def test_idle_never_touches_camera_and_reports_waiting(self):
        server = FakeServer(False, False, False)
        r = self.make(server)
        r.run(max_steps=3)
        self.assertEqual([], self.engine.calls)
        self.assertEqual(3, len(server.status))
        self.assertTrue(all(s['measuring'] is False and s['state'] == 'IDLE' for s in server.status))

    def test_five_cycles_without_waiting_for_input(self):
        server = FakeServer(*([True, False] * 5))
        r = self.make(server)
        with mock.patch('builtins.input', side_effect=AssertionError('입력을 기다리면 안 됨')):
            r.run(max_steps=10)
        self.assertEqual(5, len(self.engine.calls))
        self.assertEqual(5, r.measurements)
        self.assertEqual(2.5, self.engine.calls[0]['detect_sec'])      # 감지 시간 = 지금 - enabled_changed_at
        self.assertEqual(5, sum('카메라를 껐어요' in line for line in self.out))
        measuring = [kw for s, kw in self.states if s == 'measuring' and 'last_start' in kw]
        self.assertEqual(5, len(measuring))
        self.assertIn('카메라 열기 0.3s', measuring[0]['last_start'])

    def test_stop_file_ends_loop(self):
        stop = self.dir / 'launcher.stop'
        r = self.make(FakeServer(False, False, False), stop_file=stop)
        stop.touch()
        self.assertEqual(0, r.run(max_steps=10))
        self.assertTrue(r.stop_event.is_set())
        self.assertEqual([], self.engine.calls)

    def test_stop_during_measurement(self):
        r = self.make(FakeServer(True, True), engine=FakeEngine(results=['stop']))
        self.assertEqual(0, r.run(max_steps=5))
        self.assertEqual(1, len(self.engine.calls))

    def test_camera_error_backs_off_then_continues(self):
        r = self.make(FakeServer(True, False), engine=FakeEngine(results=['error']))
        with mock.patch.object(fl, 'RETRY_AFTER_ERROR_SEC', 0.01):
            r.run(max_steps=2)
        self.assertTrue(any('카메라를 쓰지 못했어요' in line for line in self.out))

    def test_offline_keeps_waiting(self):
        r = self.make(FakeServer('offline', 'offline', False))
        r.run(max_steps=3)
        self.assertEqual([], self.engine.calls)
        self.assertEqual(1, sum('연결할 수 없어요' in line for line in self.out))
        self.assertTrue(any('연결 복구' in line for line in self.out))

    def test_unauthorized_relogin_or_login_required(self):
        new = fl.Session('http://h', 'pyr', 'tok-new')
        r = self.make(FakeServer('401', True), on_unauthorized=lambda: new)
        r.run(max_steps=2)
        self.assertEqual('tok-new', r.client.token)
        self.assertEqual(1, len(self.engine.calls))
        r = self.make(FakeServer('401'), on_unauthorized=lambda: None)
        self.assertEqual(1, r.run(max_steps=5))
        self.assertIn('login_required', [s for s, _ in self.states])

    def test_face_missing_enrolls_when_measurement_starts(self):
        (self.faces / 'pyr.yml').unlink()

        def run_fn(cmd, **kw):
            self.runs.append(cmd)
            (self.faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
            return 0
        r = self.make(FakeServer(True), run_fn=run_fn)
        r.run(max_steps=1)
        self.assertEqual('enroll_face.py', Path(self.runs[0][1]).name)
        self.assertEqual(1, len(self.engine.calls))

    def test_hint_is_reported_while_idle(self):
        server = FakeServer(True, False)
        r = self.make(server, engine=FakeEngine(hint=edge_engine.REENROLL_HINT))
        r.run(max_steps=2)
        self.assertEqual(edge_engine.REENROLL_HINT, server.status[-1]['hint'])


class EngineHelpersTest(unittest.TestCase):
    def test_unknown_face_monitor(self):
        m = edge_engine.UnknownFaceMonitor(limit=30)
        self.assertFalse(m.update(0, faces=1, owner_faces=0))
        self.assertFalse(m.update(10, faces=0, owner_faces=0))     # 얼굴 안 보임: 끊지 않음
        self.assertFalse(m.update(29, faces=1, owner_faces=0))
        self.assertEqual('', m.hint)
        self.assertTrue(m.update(30.5, faces=1, owner_faces=0))     # 30초 넘게 모르는 얼굴만 → 안내 1번
        self.assertIn('--enroll', m.hint)
        self.assertFalse(m.update(40, faces=1, owner_faces=0))      # 다시 알리지 않음
        self.assertFalse(m.update(41, faces=1, owner_faces=1))      # 본인 인식 → 초기화
        self.assertEqual('', m.hint)

    def test_counting_recognizer_keeps_result(self):
        inner = mock.Mock()
        inner.predict.side_effect = [(0, 50.0), (0, 80.0), (1, 30.0)]
        inner.getHistograms.return_value = ['h']
        counter = {'n': 0, 'owner': 0}
        rec = edge_engine.CountingRecognizer(inner, 70.0, counter)
        self.assertEqual((0, 50.0), rec.predict('f'))
        self.assertEqual((0, 80.0), rec.predict('f'))
        self.assertEqual((1, 30.0), rec.predict('f'))
        self.assertEqual({'n': 3, 'owner': 1}, counter)               # 판정 규칙: label 0 이고 거리 < 임계값
        self.assertEqual(['h'], rec.getHistograms())

    def test_step_timer_line(self):
        t = edge_engine.StepTimer(detect_sec=1.24)
        t.add('카메라 열기', 0.3)
        t.add('첫 프레임', 0.4)
        self.assertEqual('감지 1.2s · 모델 0.0s(미리 불러둠) · 카메라 열기 0.3s · 첫 프레임 0.4s · 합계 1.9s', t.line())

    def test_open_camera_uses_dshow_on_windows(self):
        cap = mock.Mock()
        cap.isOpened.return_value = True
        fake_cv2 = types.SimpleNamespace(CAP_DSHOW=700, VideoCapture=mock.Mock(return_value=cap))
        with mock.patch.object(edge_engine, 'ON_WINDOWS', True):
            self.assertIs(cap, edge_engine.open_camera(0, fake_cv2))
        fake_cv2.VideoCapture.assert_called_once_with(0, 700)
        closed = mock.Mock()
        closed.isOpened.return_value = False
        fake_cv2.VideoCapture = mock.Mock(side_effect=[closed, cap])
        with mock.patch.object(edge_engine, 'ON_WINDOWS', True):
            edge_engine.open_camera('0', fake_cv2)
        self.assertEqual(((0,),), fake_cv2.VideoCapture.call_args_list[1][:1])   # DSHOW 실패 → 기본 방식

    def test_face_threshold_default_70(self):
        self.assertEqual(70.0, params.DEFAULT_FACE_THRESHOLD)
        text = (EDGE / 'presence.py').read_text(encoding='utf-8')
        self.assertIn("env_float('FACE_THRESHOLD', params.DEFAULT_FACE_THRESHOLD)", text)

    def test_remote_control_initial_value(self):
        rc = remote_control.RemoteControl(mock.Mock(), start=False, initial=True, quiet=True)
        self.assertTrue(rc.enabled)
        self.assertTrue(rc.received)          # 서버 값을 다시 기다리지 않고 바로 측정
        rc = remote_control.RemoteControl(mock.Mock(), start=False, quiet=True)
        self.assertFalse(rc.enabled)          # 직접 실행(detect.py)은 예전처럼 서버 값을 받을 때까지 대기


class BackgroundTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.state, self.stop = self.dir / 'launcher.state.json', self.dir / 'launcher.stop'

    def tearDown(self):
        self.tmp.cleanup()

    def test_state_file_has_no_secrets(self):
        background.write_state('idle', self.state, username='pyr', host='http://h', token=TOKEN, password='pw')
        text = self.state.read_text(encoding='utf-8')
        self.assertNotIn(TOKEN, text)
        self.assertNotIn('"password"', text)
        self.assertEqual('idle', json.loads(text)['state'])

    def test_running_and_describe(self):
        self.assertIsNone(background.running(self.state, alive=lambda pid: True))
        background.write_state('measuring', self.state, username='pyr', host='http://h', model_load_sec=5.2,
                               hint='얼굴을 다시 등록해 보세요')
        data = background.running(self.state, alive=lambda pid: True)
        self.assertIn('측정 중', background.describe(data))
        self.assertIn('모델 준비 5.2s', background.describe(data))
        self.assertIn('다시 등록', background.describe(data))
        self.assertIsNone(background.running(self.state, alive=lambda pid: False))   # 죽은 pid → 실행 중 아님
        self.assertEqual('실행 중이 아니에요.', background.describe(None))

    def test_stop_graceful_and_forced(self):
        background.write_state('idle', self.state)
        alive = iter([True, True, False])
        res = background.stop(self.state, self.stop, wait_sec=5, alive=lambda pid: next(alive), sleep=lambda s: None)
        self.assertEqual('stopped', res)
        self.assertFalse(self.stop.exists())
        background.write_state('idle', self.state)
        killed = []
        res = background.stop(self.state, self.stop, wait_sec=0.05, alive=lambda pid: True,
                              sleep=lambda s: None, kill_fn=killed.append)
        self.assertEqual('killed', res)
        self.assertEqual(1, len(killed))
        self.assertEqual('not_running', background.stop(self.state, self.stop, alive=lambda pid: False))

    def test_tee_adds_timestamps(self):
        buf = io.StringIO()
        tee = background._Tee(buf)
        tee.write('첫 줄\n둘째 ')
        tee.write('줄\n')
        lines = buf.getvalue().splitlines()
        self.assertEqual(2, len(lines))
        self.assertRegex(lines[0], r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d 첫 줄$')
        self.assertTrue(lines[1].endswith('둘째 줄'))

    def test_pythonw_path(self):
        with tempfile.TemporaryDirectory() as d:
            py = Path(d) / 'python.exe'
            py.write_text('')
            with mock.patch.object(background, 'ON_WINDOWS', True):
                self.assertEqual(str(py), background.pythonw_path(str(py)))        # pythonw 없으면 그대로
                (Path(d) / 'pythonw.exe').write_text('')
                self.assertEqual(str(Path(d) / 'pythonw.exe'), background.pythonw_path(str(py)))
            with mock.patch.object(background, 'ON_WINDOWS', False):
                self.assertEqual(str(py), background.pythonw_path(str(py)))        # Windows 가 아니면 그대로

    def test_no_test_patches_global_os_name(self):
        """os.name 을 바꿔치기하면 같은 프로세스의 pathlib 까지 WindowsPath/PosixPath 를 잘못 고른다 (Linux CI 실패 원인).
        OS 분기는 모듈의 ON_WINDOWS 를 바꿔서 테스트한다."""
        import re
        pattern = re.compile(r"""patch(\.object)?\([^)]*\bos\b[^)]*['"]name['"]|os\.name\s*=(?!=)""")
        offenders = [f'{p.name}:{i}' for p in Path(__file__).parent.glob('test_*.py')
                     for i, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1)
                     if pattern.search(line) and 'pattern' not in line]
        self.assertEqual([], offenders)


class MainModesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = self.dir / 'cfg.json'
        fl.save_config({'host': 'http://h', 'username': 'pyr'}, self.cfg)
        self.faces = self.dir / 'faces'
        self.faces.mkdir()
        self.state, self.stop = self.dir / 'launcher.state.json', self.dir / 'launcher.stop'
        self.out = []
        self.store = mock.Mock(available=True)
        self.store.get.return_value = TOKEN

    def tearDown(self):
        self.tmp.cleanup()

    def main(self, *argv, **kw):
        defaults = dict(config_path=self.cfg, faces_dir=self.faces, out=self.out.append, check_modules=False,
                        store=self.store, state_file=self.state, stop_file=self.stop, sleep_fn=lambda s: None,
                        control_fn=lambda h, t: (False, fl.OK, None), status_fn=lambda h, t, b: fl.OK)
        defaults.update(kw)
        return fl.main(list(argv), **defaults)

    def test_double_click_starts_background_and_exits(self):
        spawned = {}

        def spawn(launcher, env):
            spawned.update(env=env, launcher=launcher)
            background.write_state('idle', self.state)
            return types.SimpleNamespace(pid=os.getpid())
        self.assertEqual(0, self.main(spawn_fn=spawn, alive=lambda pid: pid == os.getpid() and 'env' in spawned))
        self.assertEqual(TOKEN, spawned['env']['BLOG_TOKEN'])          # 토큰은 환경변수로만
        self.assertNotIn('BLOG_PASS', spawned['env'])
        self.assertTrue(any('백그라운드에서 실행을 시작했어요' in line for line in self.out))
        self.assertFalse(any(TOKEN in line for line in self.out))

    def test_already_running(self):
        background.write_state('idle', self.state, username='pyr', host='http://h')
        spawn = mock.Mock()
        self.assertEqual(0, self.main(spawn_fn=spawn, alive=lambda pid: True))
        spawn.assert_not_called()
        self.assertTrue(any('이미 백그라운드에서 실행 중' in line for line in self.out))

    def test_status_and_stop(self):
        self.assertEqual(0, self.main('--status', alive=lambda pid: False))
        self.assertIn('실행 중이 아니에요', self.out[0])
        background.write_state('measuring', self.state)
        alive = iter([True, True, False])
        self.assertEqual(0, self.main('--stop', alive=lambda pid: next(alive, False)))
        self.assertTrue(any('실행기를 껐어요' in line for line in self.out))

    def test_background_without_login_writes_state_and_exits(self):
        self.store.get.return_value = None
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('BLOG_TOKEN', None)
            code = self.main('--background', alive=lambda pid: False)
        self.assertEqual(1, code)
        self.assertEqual('login_required', background.read_state(self.state)['state'])

    def test_background_runs_resident_and_takes_token_from_env(self):
        engine = FakeEngine()
        server = FakeServer(True, False)
        (self.faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
        with mock.patch.dict(os.environ, {'BLOG_TOKEN': 'tok-from-env'}, clear=False):
            code = self.main('--background', alive=lambda pid: False, engine=engine, client=mock.Mock(),
                             run_fn=mock.Mock(side_effect=AssertionError('얼굴이 있으면 등록하지 않음')),
                             control_fn=server.control, status_fn=server.put_status, max_steps=2)
            self.assertNotIn('BLOG_TOKEN', os.environ)                  # 받은 토큰은 환경에서 지운다
        self.assertEqual(0, code)
        self.assertEqual(1, len(engine.calls))
        self.assertEqual('stopped', background.read_state(self.state)['state'])
        self.store.get.assert_not_called()

    def test_enroll_appends_and_refuses_while_measuring(self):
        (self.faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
        runs = []
        code = self.main('--enroll', alive=lambda pid: False, run_fn=lambda cmd, **kw: runs.append(cmd) or 0)
        self.assertEqual(0, code)
        self.assertEqual('--append', runs[0][-1])                         # 기존 샘플에 더함
        background.write_state('measuring', self.state)
        self.assertEqual(1, self.main('--enroll', alive=lambda pid: True, run_fn=lambda cmd, **kw: 0))
        self.assertTrue(any('측정 중이라' in line for line in self.out))

    def test_experiment_path_unchanged(self):
        runs = []
        (self.faces / 'pyr.yml').write_text('lbph', encoding='utf-8')
        self.main('--always-measure', '--log-frames', control_fn=lambda h, t: (True, fl.OK, None),
                  run_fn=lambda cmd, cwd=None, env=None, **kw: runs.append((cmd, env)) or 0, alive=lambda pid: False)
        cmd, env = runs[0]
        self.assertTrue(cmd[1].endswith('detect.py'))
        self.assertEqual(('0', '1'), (env['REMOTE_CONTROL'], env['LOG_FRAMES']))
        self.assertNotIn('FOCUS_EXIT_WHEN_DISABLED', env)


class AutostartTest(unittest.TestCase):
    def test_install_writes_hidden_vbs_and_cleans_old_cmd(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / 'Startup'
            folder.mkdir()
            (folder / 'Focus Edge.cmd').write_text('old', encoding='utf-8')
            entry = autostart.install(EDGE / 'focus_launcher.py', r'C:\venv\Scripts\pythonw.exe', folder)
            text = entry.read_text(encoding='utf-16')
            self.assertIn('pythonw.exe', text)
            self.assertIn('--background', text)
            self.assertIn(', 0, False', text)                             # 창 숨김
            self.assertFalse((folder / 'Focus Edge.cmd').exists())
            self.assertTrue(autostart.is_installed(folder))
            self.assertTrue(autostart.remove(folder))
            self.assertFalse(autostart.is_installed(folder))
            self.assertFalse(autostart.remove(folder))

    def test_main_install_and_remove(self):
        with tempfile.TemporaryDirectory() as d:
            out = []
            self.assertEqual(0, fl.main(['--install-autostart'], startup_folder=d, out=out.append, store=mock.Mock()))
            self.assertTrue(autostart.is_installed(d))
            fl.main(['--remove-autostart'], startup_folder=d, out=out.append, store=mock.Mock())
            self.assertFalse(autostart.is_installed(d))

    def test_startup_dir(self):
        self.assertIsNone(autostart.startup_dir({}))
        self.assertEqual('Startup', autostart.startup_dir({'APPDATA': r'C:\Users\u\AppData\Roaming'}).name)


class ApiClientTokenTest(unittest.TestCase):
    def fake_requests(self, status):
        res = mock.Mock(status_code=status, text='')
        res.json.return_value = {}
        return types.SimpleNamespace(post=mock.Mock(), request=mock.Mock(return_value=res),
                                     RequestException=Exception)

    def test_uses_token_without_login(self):
        fake = self.fake_requests(200)
        with mock.patch.object(api_client, 'requests', fake), redirect_stdout(io.StringIO()):
            c = api_client.ApiClient(host='http://h', username='pyr', token=TOKEN, background=False,
                                     queue_path=':memory:')
            c.request('GET', '/api/control/', '제어')
        fake.post.assert_not_called()
        self.assertEqual(f'Token {TOKEN}', fake.request.call_args.kwargs['headers']['Authorization'])

    def test_token_only_401_keeps_queue(self):
        fake = self.fake_requests(401)
        with mock.patch.object(api_client, 'requests', fake), redirect_stdout(io.StringIO()) as buf:
            c = api_client.ApiClient(host='http://h', username='pyr', token=TOKEN, background=False,
                                     queue_path=':memory:')
            c.token_only = True
            c.send_event('present_start', 1_800_000_000.0, 's1')
            c.flush(now=10**12)
        fake.post.assert_not_called()
        self.assertIn('저장된 로그인이 만료됨', buf.getvalue())
        self.assertEqual(1, len(c.outbox))


if __name__ == '__main__':
    threading.excepthook = lambda args: None
    unittest.main()


class EnrollAppendTest(unittest.TestCase):
    """--enroll: 기존 LBPH 모델에 새 조명의 샘플을 더해 함께 학습 (cv2.face 가 있을 때만)."""

    @unittest.skipUnless(hasattr(sys.modules.get('cv2'), 'face'), 'opencv-contrib(cv2.face) 없음')
    def test_append_keeps_old_samples_and_adds_new(self):
        import numpy as np
        import enroll_face
        rng = np.random.default_rng(0)
        day = [rng.integers(0, 255, (200, 200), dtype=np.uint8) for _ in range(6)]
        night = [rng.integers(0, 255, (200, 200), dtype=np.uint8) for _ in range(6)]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'pyr.yml'
            enroll_face.save_model(day, path)
            enroll_face.save_model(night, path, append=True)
            rec = enroll_face.create_lbph()
            rec.read(str(path))
            self.assertEqual(12, len(rec.getHistograms()))                 # 낮 6 + 밤 6
            self.assertLess(rec.predict(day[0])[1], 1.0)                    # 둘 다 알아봄
            self.assertLess(rec.predict(night[0])[1], 1.0)
            self.assertTrue((Path(d) / 'pyr.yml.bak').exists())             # 예전 모델 보관


class ControlTimeTest(unittest.TestCase):
    def test_parse_enabled_changed_at(self):
        self.assertAlmostEqual(1764694800.0, fl.parse_ts('2025-12-02T17:00:00+00:00'))
        self.assertIsNone(fl.parse_ts(None))
        self.assertIsNone(fl.parse_ts('nope'))
