"""집계 로직 (API /api/stats/daily/ 와 웹 대시보드가 같은 계산을 쓰도록 한 곳에 둔다)."""
from django.db.models import Count, Sum

from .models import StudySession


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
