"""앱 · 웹의 '측정 시작/종료' 제어값을 따르고, Edge 실시간 상태를 서버에 보고한다.

5초(CONTROL_POLL_SEC)마다 백그라운드 스레드가
  1) PUT /api/status/  : 현재 상태(IDLE/PRESENT/DISTRACTED) + 진행 중 세션 누적 시간 (영상 · 사진 없음)
  2) GET /api/control/ : {enabled}
- 서버에 연결할 수 없으면 마지막으로 받은 값을 유지한다. 한 번도 못 받았으면 꺼짐(측정 대기)으로 시작한다.
- REMOTE_CONTROL=0 이면 제어값을 무시하고 항상 측정한다 (검증 실험 · 오프라인용). 상태 보고는 계속 시도.
네트워크는 전부 이 스레드에서 처리하므로 프레임 루프는 막히지 않는다.
"""
import os
import threading
import time

from api_client import warn


def remote_control_active():
    return os.environ.get('REMOTE_CONTROL', '1') != '0'


class RemoteControl:
    def __init__(self, client, snapshot=None, interval=None, active=None, start=True, initial=None, quiet=False):
        """snapshot: () -> dict, PUT /api/status/ 본문 (PresenceDetection.status_snapshot).
        initial: 이미 확인한 제어값 (상주 실행기가 enabled=true 를 보고 시작할 때) → 첫 폴링을 기다리지 않고 바로 그 값으로."""
        self.client = client
        self.snapshot = snapshot
        self.interval = float(interval or os.environ.get('CONTROL_POLL_SEC', 5))
        self.active = remote_control_active() if active is None else active
        self._enabled = False       # 마지막으로 받은 값 (못 받았으면 False = 측정 대기)
        self.received = False       # 서버 값을 한 번이라도 받았는지
        self.connected = None       # 마지막 폴링 성공 여부 (None = 아직 시도 안 함)
        self._stop = threading.Event()
        self._thread = None
        if initial is not None:
            self._enabled, self.received = bool(initial), True
        if quiet:
            pass
        elif not self.active:
            print('[Control] REMOTE_CONTROL=0 → 앱 제어값 무시, 항상 측정')
        else:
            print(f'[Control] 앱 · 웹의 측정 시작/종료를 {self.interval:g}초마다 확인 '
                  f'(처음엔 측정 대기, 항상 측정하려면 REMOTE_CONTROL=0)')
        if start:
            self._thread = threading.Thread(target=self._loop, name='remote-control', daemon=True)
            self._thread.start()

    @property
    def enabled(self):
        """측정해야 하는지. REMOTE_CONTROL=0 이면 항상 True."""
        return True if not self.active else self._enabled

    # ------------------------------------------------------------------
    def poll_once(self):
        """상태 보고 1회 + 제어값 확인 1회. 실패하면 마지막 값 유지."""
        if self.snapshot is not None:
            try:
                self.client.request('PUT', '/api/status/', '상태 보고', quiet=True, json=self.snapshot())
            except Exception as e:  # snapshot 오류로 스레드가 죽지 않게
                warn(f'상태 보고 실패: {type(e).__name__}: {e}')
        if not self.active:
            return
        res = self.client.request('GET', '/api/control/', '측정 제어 확인', quiet=True)
        value = None
        if res is not None:
            try:
                value = res.json().get('enabled')
            except (ValueError, AttributeError):
                value = None
        if not isinstance(value, bool):
            if self.connected is not False:
                state = '측정 중' if self._enabled else '측정 대기'
                warn(f'측정 제어값을 받지 못함 → 마지막 값 유지 ({state})')
            self.connected = False
            return
        if self.connected is False:
            print('[Control] 서버 연결 복구')
        self.connected = True
        if value != self._enabled or not self.received:
            print(f'[Control] 측정 {"시작" if value else "종료(대기)"} — 앱 · 웹 제어')
        self._enabled, self.received = value, True

    def _loop(self):
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.poll_once()
            except Exception as e:
                warn(f'제어 폴링 예외: {type(e).__name__}: {e}')
            self._stop.wait(max(0.0, self.interval - (time.monotonic() - started)))

    def stop(self):
        self._stop.set()
