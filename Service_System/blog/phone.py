"""전화번호 정규화 · 표시. 저장은 숫자만 (예: 01012345678) — 가입 중복 확인 · 친구 찾기(정확히 일치)에 같은 값을 쓴다.

전화번호는 본인 화면(친구 화면의 '내 전화번호')에서만 보여 주고, 다른 사용자 · API 응답 · 관리자 목록에는 내보내지 않는다.
"""
import re

from django.core.exceptions import ValidationError

MOBILE_RE = re.compile(r'^01[016789]\d{7,8}$')
INVALID_MSG = '휴대폰 번호 형식이 아니에요. 숫자와 - 만 입력해 주세요. (예: 010-1234-5678)'


def normalize_phone(raw):
    """'010-1234-5678' · '010 1234 5678' → '01012345678'. 휴대폰 번호 형식이 아니면 ValidationError."""
    text = (raw or '').strip()
    if re.search(r'[^0-9\-\s]', text):
        raise ValidationError(INVALID_MSG, code='invalid')
    digits = re.sub(r'\D', '', text)
    if not MOBILE_RE.match(digits):
        raise ValidationError(INVALID_MSG, code='invalid')
    return digits


def format_phone(digits):
    """'01012345678' → '010-1234-5678' (본인에게만 보여 줄 때)."""
    if len(digits) == 11:
        return f'{digits[:3]}-{digits[3:7]}-{digits[7:]}'
    if len(digits) == 10:
        return f'{digits[:3]}-{digits[3:6]}-{digits[6:]}'
    return digits


def mask_phone(digits):
    """'01012345678' → '010-****-5678' (관리자 목록용)."""
    if not digits:
        return ''
    return f'{digits[:3]}-****-{digits[-4:]}'
