"""집계 로직 (API /api/stats/daily/ 와 웹 대시보드가 같은 계산을 쓰도록 한 곳에 둔다)."""
from datetime import timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from .models import MeasureState, StudySession

OFFLINE_AFTER = timedelta(seconds=15)  # 이 시간 넘게 Edge 보고가 없으면 offline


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
