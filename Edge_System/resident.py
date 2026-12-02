"""상주 실행기(focus_launcher.py)가 띄운 detect.py 쪽 도우미 — cv2 없이 단위 테스트 가능.

실행기는 앱 · 웹에서 측정을 켤 때만 detect.py 를 띄우고, 다음 환경변수를 넘긴다.
  FOCUS_EXIT_WHEN_DISABLED=1 : 서버 제어값이 '꺼짐'이 되면 (MeasureGate 가 진행 중 세션을 닫아 전송한 다음 프레임에서)
                               프레임 루프를 끝낸다 → detect.py 종료 → 카메라 해제
  FOCUS_STOP_FILE=<경로>     : 이 파일이 생기면 루프를 끝낸다 (실행기 종료 · 로그아웃 때. Windows 에서 신호 없이 안전하게 멈추기)
  FOCUS_LAUNCH_TS=<epoch>    : 측정 시작을 감지한 시각 → 첫 프레임을 처리하면 카메라가 켜지기까지 걸린 시간을 출력
루프를 끝낸 뒤에는 detect.py 의 기존 종료 경로 그대로: PresenceDetection.close(남은 세션 전송) → ApiClient.close(전송 대기,
못 보낸 것은 오프라인 큐 파일에 남아 다음 실행 때 전송).
환경변수가 없으면(직접 python detect.py · --always-measure) 아무 일도 하지 않는다 → 예전과 똑같이 동작.
"""
import os
import time


class ResidentExit:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.exit_when_disabled = env.get('FOCUS_EXIT_WHEN_DISABLED') == '1'
        self.stop_file = env.get('FOCUS_STOP_FILE') or None
        try:
            self.launch_ts = float(env.get('FOCUS_LAUNCH_TS', ''))
        except ValueError:
            self.launch_ts = None
        self._reported = False
        self.reason = None

    def first_frame(self, now=None, out=print):
        """첫 프레임에서 한 번: 측정 시작 감지 ~ 카메라 켜짐까지 걸린 시간."""
        if self._reported or self.launch_ts is None:
            return None
        self._reported = True
        sec = max(0.0, (now or time.time()) - self.launch_ts)
        out(f'[Edge] 카메라 켜짐 — 측정 시작을 감지하고 {sec:.0f}초 걸렸어요')
        return sec

    def should_exit(self, control):
        """프레임마다 pd.update(세션 처리) 뒤에 호출. True 면 루프를 끝낸다 (이유는 self.reason)."""
        if self.stop_file and os.path.exists(self.stop_file):
            self.reason = 'stop'
            return True
        if self.exit_when_disabled and control is not None and getattr(control, 'received', False) \
                and not control.enabled:
            self.reason = 'disabled'
            return True
        return False

    def message(self):
        return {'disabled': '[Edge] 측정 종료 → 세션을 닫고 카메라를 끕니다',
                'stop': '[Edge] 실행기 종료 요청 → 세션을 닫고 카메라를 끕니다'}.get(self.reason, '')
