"""웹 대시보드 (Django 템플릿, 세션 로그인). API 와 같은 집계(stats.daily_summary)를 쓴다."""
from datetime import date as date_cls

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.urls import reverse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import friends, goals
from .ranking import PERIODS, ranking
from .models import StudySession
from .stats import GRASS_DEFAULT_WEEKS, daily_summary, grass_summary, live_status, set_enabled

RECENT_LIMIT = 10


def ko_duration(sec):
    """잔디 칸 설명용: '2시간 10분' · '2시간' · '45분' · '0분'."""
    minutes = int(sec // 60)
    h, m = divmod(minutes, 60)
    if h and m:
        return f'{h}시간 {m}분'
    return f'{h}시간' if h else f'{m}분'


def grass_view(summary):
    """grass_summary → 템플릿용 열(주) 목록. 열마다 7칸(일~토, 오늘 뒤는 None) · 그 열의 월 표시(1일이 들어 있는 열)."""
    days = summary['days']
    columns = []
    for i in range(0, len(days), 7):
        cells = []
        for d in days[i:i + 7]:
            day = date_cls.fromisoformat(d['date'])
            cells.append(dict(d, label=f'{day.month}월 {day.day}일 · 순공 {ko_duration(d["focus_sec"])}'))
        cells += [None] * (7 - len(cells))
        first = next((date_cls.fromisoformat(c['date']) for c in cells if c and c['date'].endswith('-01')), None)
        columns.append({'cells': cells, 'month': f'{first.month}월' if first else ''})
    if columns and not columns[0]['month'] and not any(c['month'] for c in columns[1:3]):
        start = date_cls.fromisoformat(days[0]['date'])          # 첫 열: 다음 월 표시와 겹치지 않으면 시작 월
        columns[0]['month'] = f'{start.month}월'
    return {'columns': columns, 'summary': summary, 'total': ko_duration(summary['total_focus_sec'])}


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
    goal = goals.progress(request.user, day, focus_sec=summary['focus_sec'])
    # 원형 차트: 목표가 있으면 목표 대비 달성률 (100% 넘으면 링은 가득, 숫자는 실제 값), 없으면 집중도
    goal_pct = round(goal['rate'] * 100) if goal['rate'] is not None else None
    goal_sec = goal['goal_sec'] or 0
    return render(request, 'study/dashboard.html', {
        'goal': goal,
        'goal_pct': goal_pct,
        'ring_pct': min(goal_pct, 100) if goal_pct is not None else None,
        'goal_h': goal_sec // 3600, 'goal_m': goal_sec % 3600 // 60,
        'goal_hours': range(0, 17), 'goal_minutes': range(0, 60, 10),
        'badge_info': goals.badges(request.user),
        'day': day,
        'is_today': day == today,
        'summary': summary,
        'focus_pct': round(summary['focus_rate'] * 100),
        # 구성 막대: 착석 대비 순공 · 딴짓 비율 (%)
        'bar_focus': round(summary['focus_sec'] / present * 100, 1) if present else 0,
        'bar_distracted': round(summary['distracted_sec'] / present * 100, 1) if present else 0,
        'sessions': sessions,
        'today': today,
        'live': live_status(request.user),
        'grass': grass_view(grass_summary(request.user, GRASS_DEFAULT_WEEKS, today)),
    })


@login_required
@require_POST
def control_toggle(request):
    """대시보드의 측정 시작/종료 버튼 (CSRF 보호 폼). API PUT /api/control/ 과 같은 값을 바꾼다."""
    set_enabled(request.user, request.POST.get('enabled') == '1')
    return redirect('dashboard')


# ---------------------------------------------------------------------- 친구 (S4)
FRIEND_ACTIONS = {'phone', 'search', 'request', 'invite'}   # /friends/<action>/
FRIEND_ITEM_ACTIONS = {'accept', 'reject', 'remove'}        # /friends/<id>/<action>/


@login_required
def friends_page(request):
    """친구 화면: 내 번호 · 번호로 찾기 · 받은 요청 · 보낸 요청 · 친구 목록 · 초대 링크.
    찾기 결과와 만든 초대 링크는 POST 뒤 세션에 한 번만 담아 보여 준다 (새로고침해도 다시 찾지 않음)."""
    data = friends.overview(request.user)
    return render(request, 'study/friends.html', dict(
        data, searches_left=friends.searches_left(request.user), search_limit=friends.SEARCH_LIMIT,
        result=request.session.pop('friend_search', None), invite=request.session.pop('friend_invite', None),
        invite_days=friends.INVITE_TTL.days))


@login_required
@require_POST
def friends_action(request, action, pk=None):
    if action not in (FRIEND_ACTIONS if pk is None else FRIEND_ITEM_ACTIONS):
        raise Http404
    user, post = request.user, request.POST
    try:
        if action == 'phone':
            friends.set_my_phone(user, post.get('phone', ''))
            messages.success(request, '내 전화번호를 저장했어요.')
        elif action == 'search':
            result = friends.search_by_phone(user, post.get('phone', ''))
            request.session['friend_search'] = result
        elif action == 'request':
            f = friends.send_request(user, post.get('target', ''))
            name = friends.display_name(f.other(user))
            messages.success(request, f'{name} 님과 친구가 되었어요.' if f.status == f.ACCEPTED
                             else f'{name} 님에게 친구 요청을 보냈어요.')
        elif action == 'accept':
            f = friends.accept(user, pk)
            messages.success(request, f'{friends.display_name(f.other(user))} 님과 친구가 되었어요.')
        elif action == 'reject':
            friends.reject(user, pk)
            messages.success(request, '요청을 거절했어요.')
        elif action == 'remove':
            friends.remove(user, pk)
            messages.success(request, '삭제했어요.')
        elif action == 'invite':
            invite = friends.create_invite(user)
            request.session['friend_invite'] = {
                'url': request.build_absolute_uri(reverse('friend-invite', args=[invite.token])),
                'expires_at': timezone.localtime(invite.expires_at).strftime('%m월 %d일 %H:%M')}
    except friends.FriendError as e:
        messages.error(request, e.message)
    return redirect('friends')


@login_required
def friend_invite(request, token):
    """초대 링크로 들어온 화면 (비로그인이면 로그인 · 가입 뒤 다시 여기로). [수락]하면 바로 친구."""
    error, invite = None, None
    try:
        invite = friends.get_invite(token)
    except friends.FriendError as e:
        error = e.message
    if request.method == 'POST' and invite is not None:
        if request.POST.get('decision') == 'accept':
            try:
                f = friends.accept_invite(request.user, token)
                messages.success(request, f'{friends.display_name(f.other(request.user))} 님과 친구가 되었어요.')
                return redirect('friends')
            except friends.FriendError as e:
                error = e.message
        else:
            messages.info(request, '초대를 받지 않았어요.')
            return redirect('friends')
    return render(request, 'study/friend_invite.html', {
        'invite': invite, 'error': error,
        'mine': invite is not None and invite.inviter_id == request.user.pk,
        'already': invite is not None and friends.relation(request.user, invite.inviter) == 'friends'})


# ---------------------------------------------------------------------- 친구 랭킹 (#21)
@login_required
def ranking_page(request):
    period = request.GET.get('period', 'day')
    if period not in PERIODS:
        period = 'day'
    data, _ = ranking(request.user, period)
    top = max((e['focus_sec'] for e in data['entries']), default=0)
    for e in data['entries']:
        e['bar'] = round(e['focus_sec'] / top * 100, 1) if top else 0
    return render(request, 'study/ranking.html', {'data': data, 'period': period, 'has_friends': data['total'] > 1,
                                                  'start': date_cls.fromisoformat(data['start'])})


# ---------------------------------------------------------------------- 일일 목표 (#20)
@login_required
@require_POST
def goal_update(request):
    """대시보드 목표 설정 (시간 · 분 선택). 0시간 0분 = 목표 해제."""
    try:
        sec = int(request.POST.get('hours', 0)) * 3600 + int(request.POST.get('minutes', 0)) * 60
        goals.set_goal(request.user, sec)
    except ValueError as e:
        messages.error(request, str(e) if '목표는' in str(e) else '목표 시간을 다시 선택해 주세요.')
    else:
        messages.success(request, '일일 목표를 해제했어요.' if not sec else f'일일 목표를 {sec // 3600}시간 {sec % 3600 // 60}분으로 정했어요.')
    return redirect('dashboard')
