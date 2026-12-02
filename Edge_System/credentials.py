"""로그인 기억 — 서버 토큰을 Windows 자격 증명 관리자(keyring)에 저장한다.

- 저장하는 것은 /api-token-auth/ 로 받은 토큰뿐 (비밀번호는 저장하지 않음)
- 저장 위치는 OS 자격 증명 저장소 (Windows: 자격 증명 관리자 → Windows 자격 증명 → "focus-edge")
  → 저장소 폴더 · 설정 파일(launcher_config.json) · 로그 · 명령줄에는 남지 않는다
- keyring 패키지가 없거나 쓸 수 있는 저장소가 없으면 available() 이 False → 실행기는 매번 비밀번호를 묻는다
"""
SERVICE = 'focus-edge'
_DEFAULT = object()  # keyring_module 을 안 주면 설치된 keyring 사용 (None 을 주면 '없음')


def _key(host, username):
    return f'{host.rstrip("/")}|{username}'


class TokenStore:
    """keyring 모듈을 감싼 토큰 저장소. 어떤 오류든 '저장 안 됨'으로 처리하고 예외를 밖으로 내지 않는다."""

    def __init__(self, keyring_module=_DEFAULT):
        self._kr = _load_keyring() if keyring_module is _DEFAULT else keyring_module

    @property
    def available(self):
        if self._kr is None:
            return False
        try:
            backend = self._kr.get_keyring()
        except Exception:  # noqa: BLE001
            return False
        name = f'{type(backend).__module__}.{type(backend).__name__}'.lower()
        # 저장할 곳이 없는 백엔드 (keyring.backends.fail.Keyring · null.Keyring) → 쓸 수 없음
        return not ('fail' in name or 'null' in name)

    def get(self, host, username):
        if not self.available:
            return None
        try:
            return self._kr.get_password(SERVICE, _key(host, username)) or None
        except Exception:  # noqa: BLE001
            return None

    def set(self, host, username, token):
        """저장 성공하면 True."""
        if not self.available or not token:
            return False
        try:
            self._kr.set_password(SERVICE, _key(host, username), token)
            return True
        except Exception:  # noqa: BLE001
            return False

    def delete(self, host, username):
        """지웠으면 True (없었거나 쓸 수 없으면 False)."""
        if not self.available:
            return False
        try:
            self._kr.delete_password(SERVICE, _key(host, username))
            return True
        except Exception:  # noqa: BLE001 — keyring.errors.PasswordDeleteError 등
            return False


def _load_keyring():
    try:
        import keyring
    except Exception:  # noqa: BLE001 — 설치 안 됨 · 백엔드 초기화 실패
        return None
    return keyring
