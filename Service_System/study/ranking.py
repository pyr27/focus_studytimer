"""친구 순공시간 랭킹 (#21) — 나 + 수락된 친구만. 응답은 표시 이름 · 순공 초 · 순위 · 나 여부뿐.

- 기간: day = 오늘, week = 이번 주 월요일 ~ 오늘 (서버 시간대 Asia/Seoul, 세션 시작 날짜 기준 — 일 집계와 같은 규칙)
- 순위: 순공 많은 순, 같으면 같은 순위 (1, 1, 3). 순공이 0 인 친구도 목록에 나온다
- 캐시: stats.cached_stats (60초). 키에 참가자 집합과 각자의 집계 세대 번호를 넣어,
  참가자 누구든 세션이 생기거나 친구 관계가 바뀌면 키가 달라진다 → 끊긴 친구가 캐시로 남아 보이는 일 없음
"""
import hashlib
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.utils import timezone

from .friends import display_name, friend_ids
from .models import StudySession
from .stats import _user_version, cached_stats

PERIODS = ('day', 'week')


def period_range(period, today=None):
    """(시작 날짜, 끝 날짜) — 양 끝 포함."""
    today = today or timezone.localdate()
    if period == 'day':
        return today, today
    if period == 'week':
        return today - timedelta(days=today.weekday()), today
    raise ValueError(period)


def compute(user, period, today=None):
    start, end = period_range(period, today)
    members = {user.pk} | friend_ids(user)
    totals = dict(StudySession.objects.filter(user_id__in=members, started_at__date__gte=start, started_at__date__lte=end)
                  .values('user_id').annotate(total=Sum('focus_sec')).values_list('user_id', 'total'))
    users = get_user_model().objects.filter(pk__in=members).only('id', 'username')
    rows = sorted(({'uid': u.pk, 'display_name': display_name(u), 'focus_sec': round(totals.get(u.pk) or 0.0, 1)}
                   for u in users), key=lambda r: (-r['focus_sec'], r['display_name'].lower()))
    entries, prev, rank = [], None, 0
    for i, r in enumerate(rows, 1):
        if r['focus_sec'] != prev:
            rank, prev = i, r['focus_sec']
        entries.append({'rank': rank, 'display_name': r['display_name'], 'focus_sec': r['focus_sec'],
                        'me': r['uid'] == user.pk})
    me = next(e for e in entries if e['me'])
    return {'period': period, 'start': start.isoformat(), 'end': end.isoformat(),
            'my_rank': me['rank'], 'total': len(entries), 'entries': entries}


def cache_name(user, period, today=None):
    start, end = period_range(period, today)
    members = sorted({user.pk} | friend_ids(user))
    stamp = ','.join(f'{uid}:{_user_version(uid)}' for uid in members)
    return f'ranking:{period}:{start}:{end}:{hashlib.sha1(stamp.encode()).hexdigest()[:16]}'


def ranking(user, period, today=None):
    """(결과, 'HIT'|'MISS')."""
    if period not in PERIODS:
        raise ValueError(period)
    return cached_stats(user, cache_name(user, period, today), lambda: compute(user, period, today))
