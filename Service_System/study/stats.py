"""집계 로직 (API /api/stats/daily/ · monthly/ · grass/ 와 웹 대시보드가 같은 계산을 쓰도록 한 곳에 둔다)."""
import calendar
import time
from datetime import date as date_cls
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import MeasureState, StudySession

OFFLINE_AFTER = timedelta(seconds=15)  # 이 시간 넘게 Edge 보고가 없으면 offline
STATS_CACHE_SEC = 60                   # 일/월 집계 API 캐시 (세션이 생기면 그 사용자 것만 즉시 무효화)


# ---------------------------------------------------------------------- 캐시 (S2)
def _version_key(user_id):
    return f'study:stats:ver:{user_id}'


def _user_version(user_id):
    """사용자별 캐시 세대 번호. 무효화 = 새 번호 → 그 사용자의 예전 키는 모두 안 맞게 된다 (다른 사용자는 그대로)."""
    v = cache.get(_version_key(user_id))
    if v is None:
        v = time.time_ns()
        cache.set(_version_key(user_id), v, None)
    return v


def invalidate_stats(user_id):
    cache.set(_version_key(user_id), time.time_ns(), None)


def cached_stats(user, name, compute):
    """(값, 'HIT'|'MISS'). 키 = 사용자 · 세대 · 이름 (예: monthly:2026-12) → 다른 사용자 값과 섞이지 않는다."""
    key = f'study:stats:{user.pk}:{_user_version(user.pk)}:{name}'
    value = cache.get(key)
    if value is not None:
        return value, 'HIT'
    value = compute()
    cache.set(key, value, STATS_CACHE_SEC)
    return value, 'MISS'


def live_status(user, now=None):
    """GET /api/status/ 응답. 보고가 15초 넘게 없으면 state='OFFLINE' (last_state 에 마지막 상태)."""
    m = MeasureState.for_user(user)
    now = now or timezone.now()
    online = m.reported_at is not None and now - m.reported_at <= OFFLINE_AFTER
    return {
        'state': m.state if online else 'OFFLINE',
        'online': online,
        'last_state': m.state,
        'measuring': m.measuring and online,
        'enabled': m.enabled,
        'reported_at': timezone.localtime(m.reported_at).isoformat() if m.reported_at else None,
        'session_started_at': timezone.localtime(m.session_started_at).isoformat() if m.session_started_at else None,
        'present_sec': round(m.present_sec, 1) if online else 0.0,
        'distracted_sec': round(m.distracted_sec, 1) if online else 0.0,
        'focus_sec': round(m.focus_sec, 1) if online else 0.0,
        'hint': m.hint if online else '',   # Edge 안내 (예: 얼굴 재등록), 새 필드 — 기존 필드는 그대로
    }


def set_enabled(user, enabled):
    m = MeasureState.for_user(user)
    if m.enabled != enabled:
        m.enabled = enabled
        m.enabled_changed_at = timezone.now()
        m.save(update_fields=['enabled', 'enabled_changed_at'])
    return m


def daily_summary(user, day):
    """그날(서버 시간대, 세션 시작 시각 기준) 합계와 집중도 = focus_sec / present_sec."""
    agg = StudySession.objects.filter(user=user, started_at__date=day).aggregate(
        present_sec=Sum('present_sec'), distracted_sec=Sum('distracted_sec'), focus_sec=Sum('focus_sec'),
        sessions=Count('id'))
    present = round(agg['present_sec'] or 0.0, 3)
    focus = round(agg['focus_sec'] or 0.0, 3)
    return {
        'date': day.isoformat(),
        'present_sec': present,
        'distracted_sec': round(agg['distracted_sec'] or 0.0, 3),
        'focus_sec': focus,
        'sessions': agg['sessions'],
        'focus_rate': round(focus / present, 4) if present else 0.0,
    }


def daily_focus_map(pairs):
    """[(user_id, date), ...] → {(user_id, date): focus_sec}. daily_summary 와 같은 기준(세션 시작 날짜, 서버 시간대)으로
    여러 사용자 · 날짜의 순공을 쿼리 1번에 구한다 (스터디 기록 목록 카드). 기록이 없는 날은 0.0."""
    pairs = {(uid, day) for uid, day in pairs if uid and day}
    if not pairs:
        return {}
    rows = (StudySession.objects
            .filter(user_id__in={u for u, _ in pairs}, started_at__date__in={d for _, d in pairs})
            .annotate(day=TruncDate('started_at')).values('user_id', 'day').annotate(focus=Sum('focus_sec')))
    found = {(r['user_id'], r['day']): round(r['focus'] or 0.0, 3) for r in rows}
    return {pair: found.get(pair, 0.0) for pair in pairs}


def parse_month(raw):
    """'YYYY-MM' → 그달 1일. 형식이 틀리면 ValueError."""
    year, month = raw.split('-')
    if len(year) != 4 or len(month) != 2:
        raise ValueError(raw)
    return date_cls(int(year), int(month), 1)


def monthly_summary(user, first_day):
    """그달 날짜별(서버 시간대, 세션 시작 시각 기준) 합계. 세션이 없는 날도 0 으로 채워 달력에 바로 쓴다."""
    last = calendar.monthrange(first_day.year, first_day.month)[1]
    rows = (StudySession.objects
            .filter(user=user, started_at__date__gte=first_day, started_at__date__lte=first_day.replace(day=last))
            .annotate(day=TruncDate('started_at'))
            .values('day')
            .annotate(present_sec=Sum('present_sec'), distracted_sec=Sum('distracted_sec'),
                      focus_sec=Sum('focus_sec'), sessions=Count('id')))
    by_day = {r['day']: r for r in rows}
    days = []
    for d in range(1, last + 1):
        day = first_day.replace(day=d)
        r = by_day.get(day, {})
        days.append({
            'date': day.isoformat(),
            'focus_sec': round(r.get('focus_sec') or 0.0, 3),
            'present_sec': round(r.get('present_sec') or 0.0, 3),
            'distracted_sec': round(r.get('distracted_sec') or 0.0, 3),
            'sessions': r.get('sessions', 0),
        })
    focus = [d['focus_sec'] for d in days]
    return {
        'month': first_day.strftime('%Y-%m'),
        'days': days,
        'total_focus_sec': round(sum(focus), 3),
        'max_focus_sec': max(focus),
        'active_days': sum(1 for f in focus if f > 0),
    }


# ---------------------------------------------------------------------- 스터디 잔디
GRASS_DEFAULT_WEEKS = 26
GRASS_MAX_WEEKS = 53
GRASS_LEVEL_BOUNDS_SEC = (3600, 7200, 14400)   # 앱 달력 히트맵과 같은 기준: 1h · 2h · 4h (CalendarLogic.LEVEL_BOUNDS_SEC)


def grass_level(focus_sec):
    """0: 공부 안 함 · 1: 1시간 미만 · 2: 1~2시간 · 3: 2~4시간 · 4: 4시간 이상 (1초 미만은 0, 달력과 같음)."""
    if focus_sec < 1:
        return 0
    for level, bound in enumerate(GRASS_LEVEL_BOUNDS_SEC, start=1):
        if focus_sec < bound:
            return level
    return 4


def grass_start(today, weeks):
    """잔디 첫 칸 = (weeks-1) 주 전 그 주의 일요일. 열 = 주(일~토), 마지막 열이 이번 주."""
    this_sunday = today - timedelta(days=(today.weekday() + 1) % 7)   # weekday(): 월=0 … 일=6
    return this_sunday - timedelta(weeks=weeks - 1)


def _active_dates(user, end):
    """end 이전(포함) 공부한 날 (그날 순공 합 1초 이상) — 연속 일수가 잔디 구간 앞까지 이어질 때만 쓴다."""
    rows = (StudySession.objects.filter(user=user, started_at__date__lte=end)
            .annotate(day=TruncDate('started_at')).values('day').annotate(total=Sum('focus_sec'))
            .filter(total__gte=1).values_list('day', flat=True))
    return set(rows)


def current_streak(user, today, active, window_start):
    """오늘까지 연속 공부 일수. 오늘 아직 기록이 없으면 어제까지 센다 (하루가 끝나지 않았으므로 끊긴 것으로 보지 않음).
    active: 잔디 구간(window_start ~ today)의 공부한 날 — 연속이 구간 앞으로 이어지면 그 앞만 한 번 더 조회."""
    day = today if today in active else today - timedelta(days=1)
    streak = 0
    while day >= window_start and day in active:
        streak += 1
        day -= timedelta(days=1)
    if day < window_start:
        earlier = _active_dates(user, day)
        while day in earlier:
            streak += 1
            day -= timedelta(days=1)
    return streak


def grass_summary(user, weeks=GRASS_DEFAULT_WEEKS, today=None):
    """GET /api/stats/grass/ — 최근 weeks 주 날짜별 순공 (서버 시간대, 세션 시작 시각 기준 = 일 · 월 집계와 같음).
    days 는 첫 주 일요일 ~ 오늘 (이번 주의 남은 날은 없음) → 7개씩 끊으면 열(주) 하나."""
    today = today or timezone.localdate()
    start = grass_start(today, weeks)
    rows = (StudySession.objects
            .filter(user=user, started_at__date__gte=start, started_at__date__lte=today)
            .annotate(day=TruncDate('started_at')).values('day').annotate(focus_sec=Sum('focus_sec')))
    by_day = {r['day']: round(r['focus_sec'] or 0.0, 3) for r in rows}
    days = []
    day = start
    while day <= today:
        focus = by_day.get(day, 0.0)
        days.append({'date': day.isoformat(), 'focus_sec': focus, 'level': grass_level(focus)})
        day += timedelta(days=1)
    focus = [d['focus_sec'] for d in days]
    active = {date_cls.fromisoformat(d['date']) for d in days if d['level']}
    return {
        'weeks': weeks,
        'start': start.isoformat(),
        'end': today.isoformat(),
        'days': days,
        'total_focus_sec': round(sum(focus), 3),
        'active_days': len(active),
        'streak_days': current_streak(user, today, active, start),
        'max_focus_sec': max(focus),
        'level_bounds_sec': list(GRASS_LEVEL_BOUNDS_SEC),
    }


def parse_weeks(raw):
    """?weeks= (생략 시 26). 1~53 정수가 아니면 ValueError."""
    if raw in (None, ''):
        return GRASS_DEFAULT_WEEKS
    weeks = int(raw)
    if not 1 <= weeks <= GRASS_MAX_WEEKS:
        raise ValueError(raw)
    return weeks
