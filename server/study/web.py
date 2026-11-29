"""웹 대시보드 (Django 템플릿, 세션 로그인). API 와 같은 집계(stats.daily_summary)를 쓴다."""
from datetime import date as date_cls

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from .models import StudySession
from .stats import daily_summary

RECENT_LIMIT = 10


@login_required
def dashboard(request):
    """로그인한 사용자의 오늘(또는 ?date=YYYY-MM-DD) 통계와 최근 세션."""
    today = timezone.localdate()
    try:
        day = date_cls.fromisoformat(request.GET['date']) if request.GET.get('date') else today
    except ValueError:
        day = today
    summary = daily_summary(request.user, day)
    sessions = list(StudySession.objects.filter(user=request.user).order_by('-started_at')[:RECENT_LIMIT])
    present = summary['present_sec']
    return render(request, 'study/dashboard.html', {
        'day': day,
        'is_today': day == today,
        'summary': summary,
        'focus_pct': round(summary['focus_rate'] * 100),
        # 구성 막대: 재석 대비 순공 · 딴짓 비율 (%)
        'bar_focus': round(summary['focus_sec'] / present * 100, 1) if present else 0,
        'bar_distracted': round(summary['distracted_sec'] / present * 100, 1) if present else 0,
        'sessions': sessions,
        'today': today,
    })
