"""실행기 비정상 종료 추적 테스트 (12/4 모델을 불러 둔 뒤 로그 없이 사라진 문제) — 서버 · 카메라 없이.

- 처리 안 된 예외(메인 · 스레드) · 네이티브 크래시(faulthandler)가 launcher.log 에 남는다 (별도 프로세스로 확인)
- 정상 종료면 '[실행기] 프로세스 종료' 줄 → 이 줄 없이 끊기면 밖에서 강제로 꺼진 것
- 대기 · 측정 중에도 10분마다 한 줄 + 상태 파일 last_activity 갱신, --status 에 마지막 활동 시각
- 실행 중이 아닌데 상태가 'stopped' 가 아니면 --status 가 비정상 종료로 알려 준다
실행: cd Edge_System && python -m unittest tests/test_launcher_logging.py
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest import mock

EDGE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EDGE))
for _name in ('cv2', 'numpy', 'requests'):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = types.ModuleType(_name)

import background  # noqa: E402
import focus_launcher as fl  # noqa: E402


def run_child(body, log):
    """별도 파이썬에서 install_crash_logging 을 켜고 body 실행 → (종료 코드, 로그 내용)."""
    code = textwrap.dedent(f'''
        import sys
        sys.path.insert(0, {str(EDGE)!r})
        import background
        background.install_crash_logging(background.redirect_output({str(log)!r}))
    ''') + textwrap.dedent(body)
    proc = subprocess.run([sys.executable, '-c', code], cwd=str(EDGE), capture_output=True, timeout=60)
    return proc.returncode, Path(log).read_text(encoding='utf-8', errors='replace')


class CrashLoggingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / 'launcher.log'

    def test_normal_exit_leaves_exit_marker(self):
        code, text = run_child("print('대기 중')", self.log)
        self.assertEqual(code, 0)
        self.assertIn('비정상 종료 기록 켜짐', text)
        self.assertIn('[실행기] 프로세스 종료', text)

    def test_unhandled_exception_is_logged_with_traceback(self):
        code, text = run_child("raise RuntimeError('모델 스레드 밖에서 터짐')", self.log)
        self.assertNotEqual(code, 0)
        self.assertIn('처리되지 않은 예외로 종료', text)
        self.assertIn('RuntimeError: 모델 스레드 밖에서 터짐', text)
        self.assertIn('Traceback', text)
        self.assertIn('[실행기] 프로세스 종료', text)          # 예외로 끝나도 '끝났다'는 기록은 남는다

    def test_thread_exception_is_logged(self):
        code, text = run_child('''
            import threading
            t = threading.Thread(target=lambda: 1 / 0, name='model-load')
            t.start(); t.join()
        ''', self.log)
        self.assertEqual(code, 0)
        self.assertIn('스레드 model-load 에서 처리되지 않은 예외: ZeroDivisionError', text)

    def test_native_crash_is_logged_by_faulthandler(self):
        code, text = run_child('import faulthandler; faulthandler._sigsegv()', self.log)
        self.assertNotEqual(code, 0)
        self.assertRegex(text, r'Fatal Python error|Windows fatal exception|Segmentation fault')
        self.assertNotIn('[실행기] 프로세스 종료', text)        # 크래시는 종료 줄 없이 스택만

    def test_foreground_also_writes_console(self):
        console = mock.Mock()
        with open(self.log, 'a', encoding='utf-8') as f:
            tee = background._Tee(f, console)
            tee.write('[대기] 대기 중\n')
        console.write.assert_called_once_with('[대기] 대기 중\n')
        self.assertIn('[대기] 대기 중', self.log.read_text(encoding='utf-8'))


class HeartbeatTest(unittest.TestCase):
    def make(self, clock, activity, faces):
        return fl.Resident(fl.Session('http://h', 'pyr', 'tok'), mock.Mock(hint=''), mock.Mock(),
                           control_fn=lambda *a: (False, 'ok', None), status_fn=lambda *a: 'ok', faces_dir=faces,
                           out=self.out.append, poll_sec=0.0, activity_fn=activity, clock=clock)

    def test_idle_logs_every_ten_minutes(self):
        self.assertEqual(600, fl.HEARTBEAT_SEC)
        self.out, now, beats = [], [0.0], []
        r = self.make(lambda: now[0], lambda: beats.append(now[0]), Path(tempfile.gettempdir()))
        for t in (1.0, 300.0, 599.0):                          # 10분 전 → 기록 없음
            now[0] = t
            r.step()
        self.assertEqual([line for line in self.out if '대기 중 (카메라' in line], [])
        now[0] = 600.0
        r.step()
        now[0] = 900.0
        r.step()
        now[0] = 1200.0
        r.step()
        lines = [line for line in self.out if '[대기] 대기 중 (카메라 꺼짐)' in line]
        self.assertEqual(len(lines), 2)                        # 600 · 1200
        self.assertIn(f'pid {os.getpid()}', lines[0])
        self.assertEqual(beats, [600.0, 1200.0])

    def test_offline_heartbeat_says_so(self):
        self.out, now = [], [0.0]
        r = self.make(lambda: now[0], None, Path(tempfile.gettempdir()))
        r.offline = True
        now[0] = 601.0
        self.assertTrue(r.heartbeat('[대기] 서버 연결 안 됨 · 다시 시도하는 중'))
        self.assertIn('서버 연결 안 됨', self.out[-1])


class StatusActivityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'launcher.state.json'

    def test_note_activity_updates_only_own_state(self):
        background.write_state('idle', self.state, username='pyr')
        data = json.loads(self.state.read_text(encoding='utf-8'))
        data['last_activity'] = '2026-12-04 16:07:21'
        self.state.write_text(json.dumps(data), encoding='utf-8')
        self.assertIsNotNone(background.note_activity(self.state))
        after = json.loads(self.state.read_text(encoding='utf-8'))
        self.assertNotEqual(after['last_activity'], '2026-12-04 16:07:21')
        self.assertEqual(after['state'], 'idle')                # 상태 · 시작 시각은 그대로
        after['pid'] = 1                                         # 다른 프로세스의 상태 → 건드리지 않음
        self.state.write_text(json.dumps(after), encoding='utf-8')
        self.assertIsNone(background.note_activity(self.state))

    def test_status_shows_last_activity(self):
        background.write_state('idle', self.state, username='pyr', host='http://h')
        text = background.describe(background.running(self.state, alive=lambda pid: True))
        self.assertIn('마지막 활동: ', text)

    def test_status_reports_abnormal_exit(self):
        self.state.write_text(json.dumps({'pid': 16616, 'state': 'idle', 'since': '2026-12-04 16:06:24',
                                          'last_activity': '2026-12-04 18:17:24'}), encoding='utf-8')
        out = []
        fl.main(['--status'], out=out.append, state_file=self.state, alive=lambda pid: False,
                startup_folder=Path(self.tmp.name))
        self.assertIn('비정상 종료로 보여요', out[0])
        self.assertIn('마지막 활동 2026-12-04 18:17:24', out[0])

    def test_status_after_normal_stop(self):
        background.write_state('stopped', self.state)
        self.assertIn('마지막 종료', background.describe_stopped(background.read_state(self.state)))
        self.assertEqual('실행 중이 아니에요.', background.describe_stopped(None))


if __name__ == '__main__':
    unittest.main()
