"""친구 (S4) — API(/api/friends/…)와 웹(/friends/)이 같이 쓰는 규칙.

- 친구 = Friendship.status == accepted 인 관계 (요청 → 상대가 수락). 거절 · 삭제 · 취소는 행 삭제
- 전화번호 찾기: 정확히 일치할 때만, 결과는 표시 이름(아이디)만. 사용자 id · 번호는 내보내지 않고
  요청에 쓸 서명된 target(10분 유효)만 준다. 사용자당 1시간에 SEARCH_LIMIT 번까지 (번호 대입 방지)
- 초대 링크: 추측할 수 없는 token(secrets), INVITE_TTL 뒤 만료, 한 번 수락되면 끝. 링크로 들어온 사람이 수락하면 바로 친구
  (만든 사람은 링크를 만들 때 이미 동의한 것으로 본다)
"""
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from blog.models import Profile
from blog.phone import format_phone, normalize_phone

from .models import FriendInvite, Friendship, PhoneSearch

SEARCH_LIMIT = 10                    # 시간당 전화번호 찾기 횟수
SEARCH_WINDOW = timedelta(hours=1)
INVITE_TTL = timedelta(days=3)
TARGET_MAX_AGE = 600                 # 찾기 결과로 요청을 보낼 수 있는 시간 (초)
TARGET_SALT = 'study.friends.target'

User = get_user_model()


class FriendError(Exception):
    """사용자에게 보여 줄 한국어 메시지 + HTTP 상태."""

    def __init__(self, message, status=400, code='invalid', retry_after=None):
        super().__init__(message)
        self.message, self.status, self.code, self.retry_after = message, status, code, retry_after


def display_name(user):
    return user.username


# ---------------------------------------------------------------------- 조회
def friend_ids(user):
    """수락된 친구들의 user id 집합 (랭킹 · 권한 판정에 쓴다)."""
    rows = Friendship.objects.filter(Q(requester=user) | Q(recipient=user), status=Friendship.ACCEPTED)
    return {r.recipient_id if r.requester_id == user.pk else r.requester_id for r in rows}


def pair(a, b):
    """a, b 사이의 Friendship (방향 무관) 또는 None."""
    return Friendship.objects.filter(Q(requester=a, recipient=b) | Q(requester=b, recipient=a)).first()


def relation(user, other):
    """'self' · 'friends' · 'sent'(내가 요청) · 'received'(상대가 요청) · None."""
    if other.pk == user.pk:
        return 'self'
    f = pair(user, other)
    if f is None:
        return None
    if f.status == Friendship.ACCEPTED:
        return 'friends'
    return 'sent' if f.requester_id == user.pk else 'received'


def overview(user):
    """친구 화면 한 번에: 내 번호(본인만) · 친구 · 받은 요청 · 보낸 요청. id 는 Friendship id (사용자 id 아님)."""
    rows = (Friendship.objects.filter(Q(requester=user) | Q(recipient=user))
            .select_related('requester', 'recipient').order_by('-accepted_at', '-created_at'))
    friends, received, sent = [], [], []
    for f in rows:
        item = {'id': f.pk, 'display_name': display_name(f.other(user))}
        if f.status == Friendship.ACCEPTED:
            friends.append(dict(item, since=f.accepted_at))
        elif f.recipient_id == user.pk:
            received.append(dict(item, created_at=f.created_at))
        else:
            sent.append(dict(item, created_at=f.created_at))
    friends.sort(key=lambda x: x['display_name'].lower())
    return {'my_phone': my_phone(user), 'friends': friends, 'received': received, 'sent': sent}


# ---------------------------------------------------------------------- 내 전화번호 (본인만)
def my_phone(user):
    profile = Profile.objects.filter(user=user).first()
    return format_phone(profile.phone) if profile and profile.phone else None


def set_my_phone(user, raw):
    """친구 화면에서 번호 등록 · 변경 (예전 계정 · 관리자가 만든 계정용). 다른 사람이 쓰는 번호면 거절."""
    try:
        phone = normalize_phone(raw)
    except Exception as e:  # ValidationError
        raise FriendError(e.messages[0] if hasattr(e, 'messages') else str(e))
    if Profile.objects.filter(phone=phone).exclude(user=user).exists():
        raise FriendError('이미 다른 계정에 등록된 전화번호예요.', code='duplicate')
    try:
        with transaction.atomic():
            Profile.objects.update_or_create(user=user, defaults={'phone': phone})
    except IntegrityError:
        raise FriendError('이미 다른 계정에 등록된 전화번호예요.', code='duplicate')
    return format_phone(phone)


# ---------------------------------------------------------------------- 전화번호로 찾기
def searches_left(user, now=None):
    now = now or timezone.now()
    used = PhoneSearch.objects.filter(user=user, at__gte=now - SEARCH_WINDOW).count()
    return max(0, SEARCH_LIMIT - used)


def make_target(user_id):
    return signing.dumps({'u': user_id}, salt=TARGET_SALT, compress=True)


def read_target(target):
    try:
        return signing.loads(target, salt=TARGET_SALT, max_age=TARGET_MAX_AGE)['u']
    except (signing.BadSignature, KeyError, TypeError):
        raise FriendError('찾기 결과가 만료되었어요. 전화번호로 다시 찾아 주세요.', code='target_expired')


def search_by_phone(user, raw, now=None):
    """정확히 일치하는 번호의 사용자 → {'found', 'display_name', 'relation', 'target', 'searches_left'}.
    형식이 틀리면(번호를 조회하지 않음) 횟수에 넣지 않는다. 한도를 넘으면 429."""
    try:
        phone = normalize_phone(raw)
    except Exception as e:
        raise FriendError(e.messages[0] if hasattr(e, 'messages') else str(e))
    now = now or timezone.now()
    with transaction.atomic():
        oldest = (PhoneSearch.objects.filter(user=user, at__gte=now - SEARCH_WINDOW).order_by('at')
                  .values_list('at', flat=True))
        if len(oldest) >= SEARCH_LIMIT:
            retry = int((oldest[0] + SEARCH_WINDOW - now).total_seconds()) + 1
            raise FriendError(f'전화번호 찾기는 1시간에 {SEARCH_LIMIT}번까지예요. 잠시 후 다시 시도해 주세요.',
                              status=429, code='rate_limited', retry_after=max(retry, 1))
        PhoneSearch.objects.create(user=user)
    left = searches_left(user, now)
    profile = Profile.objects.filter(phone=phone).select_related('user').first()
    if profile is None or not profile.user.is_active:
        return {'found': False, 'searches_left': left}
    other = profile.user
    rel = relation(user, other)
    result = {'found': True, 'display_name': display_name(other), 'relation': rel, 'searches_left': left}
    if rel is None or rel == 'received':
        result['target'] = make_target(other.pk)
    return result


# ---------------------------------------------------------------------- 요청 · 수락 · 거절 · 삭제
def send_request(user, target):
    """찾기 결과의 target 으로 요청. 상대가 이미 나에게 요청했다면 바로 친구가 된다."""
    other = User.objects.filter(pk=read_target(target), is_active=True).first()
    if other is None:
        raise FriendError('사용자를 찾을 수 없어요.', status=404, code='not_found')
    return request_user(user, other)


def request_user(user, other):
    if other.pk == user.pk:
        raise FriendError('나에게는 친구 요청을 보낼 수 없어요.', code='self')
    with transaction.atomic():
        f = pair(user, other)
        if f is not None:
            if f.status == Friendship.ACCEPTED:
                raise FriendError(f'{display_name(other)} 님과는 이미 친구예요.', code='already_friends')
            if f.requester_id == user.pk:
                raise FriendError(f'{display_name(other)} 님에게 이미 요청을 보냈어요.', code='already_sent')
            f.status, f.accepted_at = Friendship.ACCEPTED, timezone.now()  # 서로 요청 → 친구
            f.save(update_fields=['status', 'accepted_at'])
            return f
        return Friendship.objects.create(requester=user, recipient=other)


def _mine(user, friendship_id, **filters):
    f = (Friendship.objects.filter(Q(requester=user) | Q(recipient=user), pk=friendship_id, **filters)
         .select_related('requester', 'recipient').first())
    if f is None:
        raise FriendError('요청을 찾을 수 없어요.', status=404, code='not_found')
    return f


def accept(user, friendship_id):
    f = _mine(user, friendship_id, recipient=user, status=Friendship.PENDING)
    f.status, f.accepted_at = Friendship.ACCEPTED, timezone.now()
    f.save(update_fields=['status', 'accepted_at'])
    return f


def reject(user, friendship_id):
    _mine(user, friendship_id, recipient=user, status=Friendship.PENDING).delete()


def remove(user, friendship_id):
    """친구 삭제 또는 보낸 요청 취소 (양쪽 누구나)."""
    f = _mine(user, friendship_id)
    if f.status == Friendship.PENDING and f.recipient_id == user.pk:
        raise FriendError('받은 요청은 거절해 주세요.', code='use_reject')
    f.delete()


# ---------------------------------------------------------------------- 초대 링크
def create_invite(user, now=None):
    now = now or timezone.now()
    return FriendInvite.objects.create(inviter=user, token=secrets.token_urlsafe(32), expires_at=now + INVITE_TTL)


def get_invite(token, now=None):
    """유효한 초대 또는 FriendError (없음 · 만료 · 사용됨 — 이유는 구분해서 알려 준다)."""
    invite = FriendInvite.objects.filter(token=token or '').select_related('inviter').first()
    if invite is None:
        raise FriendError('초대 링크를 찾을 수 없어요. 주소를 다시 확인해 주세요.', status=404, code='not_found')
    if invite.used_at is not None:
        raise FriendError('이미 사용된 초대 링크예요. 새 링크를 받아 주세요.', status=410, code='used')
    if (now or timezone.now()) >= invite.expires_at:
        raise FriendError('만료된 초대 링크예요. 새 링크를 받아 주세요.', status=410, code='expired')
    return invite


def accept_invite(user, token, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        invite = get_invite(token, now)
        invite = FriendInvite.objects.select_for_update().get(pk=invite.pk)
        if invite.used_at is not None:
            raise FriendError('이미 사용된 초대 링크예요. 새 링크를 받아 주세요.', status=410, code='used')
        inviter = invite.inviter
        if inviter.pk == user.pk:
            raise FriendError('내가 만든 초대 링크예요. 친구에게 보내 주세요.', code='self')
        f = pair(user, inviter)
        if f is None:
            f = Friendship.objects.create(requester=inviter, recipient=user, status=Friendship.ACCEPTED,
                                          accepted_at=now, via_invite=True)
        elif f.status != Friendship.ACCEPTED:
            f.status, f.accepted_at, f.via_invite = Friendship.ACCEPTED, now, True
            f.save(update_fields=['status', 'accepted_at', 'via_invite'])
        invite.used_by, invite.used_at = user, now
        invite.save(update_fields=['used_by', 'used_at'])
    return f
