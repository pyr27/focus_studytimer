"""웹 대시보드 (Django 템플릿, 세션 로그인). API 와 같은 집계(stats.daily_summary)를 쓴다."""
from datetime import date as date_cls

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import StudySession
from .stats import daily_summary, live_status, set_enabled

RECENT_LIMIT = 10


def landing(request):
    """사이트 첫 화면 (/): 비로그인 → 서비스 소개, 로그인 상태 → 대시보드."""
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'study/landing.html')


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
        'live': live_status(request.user),
    })


@login_required
@require_POST
def control_toggle(request):
    """대시보드의 측정 시작/종료 버튼 (CSRF 보호 폼). API PUT /api/control/ 과 같은 값을 바꾼다."""
    set_enabled(request.user, request.POST.get('enabled') == '1')
    return redirect('dashboard')
