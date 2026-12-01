"""일일 목표 · 뱃지 (#20). API(/api/goal/ · /api/badges/) · 웹 대시보드 · 세션 저장 신호가 같이 쓴다.

- 목표: DailyGoal(date, goal_sec) — 그날 이후 다음 변경 전까지 적용. 0 이면 목표 없음
- 달성률 = 그날 순공 ÷ 그날 목표 (목표 없으면 None → 화면은 집중도로)
- 뱃지는 서버에서만 판정 (세션 저장 · 목표 변경 · 뱃지 조회 때). 한 번 받으면 유지
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import Badge, DailyGoal, StudySession

MIN_GOAL_SEC = 10 * 60          # 10분
MAX_GOAL_SEC = 16 * 3600        # 16시간
STREAK_DAYS = 3
TOTAL_HOURS = 10
STREAK_LOOKBACK_DAYS = 400

BADGES = [  # (code, 이름, 조건 설명)
    ('first_session', '첫 측정', '첫 공부 세션을 기록했어요'),
    ('streak3', f'{STREAK_DAYS}일 연속 목표 달성', f'{STREAK_DAYS}일 연속으로 일일 목표를 채웠어요'),
    ('total10h', f'누적 {TOTAL_HOURS}시간', f'순공부시간이 모두 합쳐 {TOTAL_HOURS}시간을 넘었어요'),
]
BADGE_CODES = [code for code, _, _ in BADGES]


# ---------------------------------------------------------------------- 목표
def goal_for(user, day):
    """그날 적용되는 목표(초). 없으면 0."""
    g = DailyGoal.objects.filter(user=user, date__lte=day).order_by('-date').only('goal_sec').first()
    return g.goal_sec if g else 0


def set_goal(user, goal_sec, today=None):
    """오늘부터 적용할 목표. None/0 이면 목표 해제. 범위 밖이면 ValueError (한국어 메시지)."""
    goal_sec = int(goal_sec or 0)
    if goal_sec and not (MIN_GOAL_SEC <= goal_sec <= MAX_GOAL_SEC):
        raise ValueError(f'목표는 {MIN_GOAL_SEC // 60}분에서 {MAX_GOAL_SEC // 3600}시간 사이로 정해 주세요.')
    today = today or timezone.localdate()
    DailyGoal.objects.update_or_create(user=user, date=today, defaults={'goal_sec': goal_sec})
    check_badges(user)
    return goal_sec


def day_focus(user, day):
    agg = StudySession.objects.filter(user=user, started_at__date=day).aggregate(s=Sum('focus_sec'))
    return round(agg['s'] or 0.0, 1)


def progress(user, day=None, focus_sec=None):
    """{'date', 'goal_sec', 'focus_sec', 'rate', 'achieved'} — rate 는 1 을 넘을 수 있다 (목표 없으면 None)."""
    day = day or timezone.localdate()
    goal = goal_for(user, day)
    focus = day_focus(user, day) if focus_sec is None else round(float(focus_sec), 1)
    rate = round(focus / goal, 4) if goal else None
    return {'date': day.isoformat(), 'goal_sec': goal or None, 'focus_sec': focus, 'rate': rate,
            'achieved': bool(goal) and focus >= goal}


# ---------------------------------------------------------------------- 연속 달성 · 뱃지
def daily_totals(user, since):
    rows = (StudySession.objects.filter(user=user, started_at__date__gte=since)
            .annotate(day=TruncDate('started_at')).values('day').annotate(total=Sum('focus_sec')))
    return {r['day']: r['total'] or 0.0 for r in rows}


def achieved_days(user, today=None):
    """목표를 채운 날짜 집합 (최근 STREAK_LOOKBACK_DAYS 일, 그날의 목표 기준)."""
    today = today or timezone.localdate()
    since = today - timedelta(days=STREAK_LOOKBACK_DAYS)
    goals = list(DailyGoal.objects.filter(user=user, date__lte=today).order_by('date').values_list('date', 'goal_sec'))
    if not goals:
        return set()
    totals = daily_totals(user, since)
    days, gi, current = set(), 0, 0
    day = since
    while day <= today:
        while gi < len(goals) and goals[gi][0] <= day:
            current = goals[gi][1]
            gi += 1
        if current and totals.get(day, 0.0) >= current:
            days.add(day)
        day += timedelta(days=1)
    return days


def current_streak(user, today=None):
    """오늘(아직 못 채웠으면 어제)까지 이어진 연속 달성 일수."""
    today = today or timezone.localdate()
    days = achieved_days(user, today)
    day = today if today in days else today - timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= timedelta(days=1)
    return n


def longest_streak(days):
    best = run = 0
    for day in sorted(days):
        run = run + 1 if (day - timedelta(days=1)) in days else 1
        best = max(best, run)
    return best


def check_badges(user, today=None):
    """조건을 새로 채운 뱃지를 준다 → 새로 받은 code 목록."""
    have = set(Badge.objects.filter(user=user).values_list('code', flat=True))
    earned = []
    sessions = StudySession.objects.filter(user=user)
    if 'first_session' not in have and sessions.exists():
        earned.append('first_session')
    if 'total10h' not in have and (sessions.aggregate(s=Sum('focus_sec'))['s'] or 0) >= TOTAL_HOURS * 3600:
        earned.append('total10h')
    if 'streak3' not in have and longest_streak(achieved_days(user, today)) >= STREAK_DAYS:
        earned.append('streak3')
    for code in earned:
        try:
            with transaction.atomic():
                Badge.objects.create(user=user, code=code)
        except IntegrityError:  # 동시에 두 번 판정된 경우
            pass
    return earned


def badges(user, today=None):
    """뱃지 전체 목록 (받은 것 · 아직인 것) + 현재 연속 달성 일수. 조회할 때도 판정한다."""
    check_badges(user, today)
    got = {b.code: b.earned_at for b in Badge.objects.filter(user=user)}
    return {
        'badges': [{'code': code, 'name': name, 'description': desc, 'earned': code in got,
                    'earned_at': got.get(code)} for code, name, desc in BADGES],
        'streak': current_streak(user, today),
    }
