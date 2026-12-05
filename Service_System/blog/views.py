from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from datetime import date as date_cls

from django.db.models import Q
from django.db.models.functions import Coalesce, TruncDate
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from .models import Post, Profile
from .forms import PostForm, SignupForm
from rest_framework import viewsets
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .serializers import PostSerializer
from . import records

PAGE_SIZE = 12  # 스터디 기록 목록 한 페이지 글 수
DEFAULT_IMAGE = Post._meta.get_field('image').default  # 사진 없이 만든 글(예전 API)의 기본값 → 썸네일 대신 자리표시


def post_day(post):
    """기록한 공부 날짜 (study_date). 없으면 게시일 · 작성일 (서버 시간대)."""
    return post.study_date or timezone.localdate(post.published_date or post.created_date)


def has_photo(post):
    return bool(post.image) and post.image.name != DEFAULT_IMAGE


def attach_record_meta(posts):
    """각 글에 day(공부한 날) · has_photo · linked(연결된 측정 구간 요약, 없으면 None) 를 붙인다.
    세션은 prefetch_related('sessions') 로 한 번에 가져온다."""
    posts = list(posts)
    for post in posts:
        post.day = post_day(post)
        post.has_photo = has_photo(post)
        post.linked = records.summary(post.sessions.all())
    return posts


def editor_context(request, form, post=None):
    """작성 · 수정 화면: 고른 날짜의 본인 세션 묶음과 선택 상태 (화면을 처음 그릴 때 — 날짜를 바꾸면 JS 가 다시 불러온다)."""
    raw = form.data.get('study_date') if form.is_bound else form.initial.get('study_date')
    try:
        day = raw if isinstance(raw, date_cls) else date_cls.fromisoformat(str(raw))
    except (TypeError, ValueError):
        day = timezone.localdate()
    if form.is_bound:
        selected = set()
        for part in form.data.getlist('sessions'):
            selected |= {int(x) for x in part.split(',') if x.strip().isdigit()}
    else:
        selected = set(post.sessions.values_list('pk', flat=True)) if post else set()
    groups = records.group_sessions(records.day_sessions(request.user, day))
    for g in groups:
        g['selected'] = bool(selected & set(g['ids']))
    return {'form': form, 'post': post, 'day': day, 'groups': groups,
            'selected_focus': sum(g['focus_sec'] for g in groups if g['selected'])}


def default_title(day=None):
    """작성 화면 제목 기본값: '12월 1일 공부 기록'."""
    day = day or timezone.localdate()
    return f'{day.month}월 {day.day}일 공부 기록'


def own_post_or_404(request, pk):
    """스터디 기록은 본인 글만: 다른 사람 글(관리자 포함)은 있어도 404 — 존재 여부도 알 수 없게."""
    return get_object_or_404(Post, pk=pk, author=request.user)


@login_required
def post_list(request):
    """내 스터디 기록만 (로그인 필수). 검색도 내 글 안에서."""
    posts = (Post.objects.filter(author=request.user, published_date__lte=timezone.now())
             .select_related('author').prefetch_related('sessions')
             .annotate(day_key=Coalesce('study_date', TruncDate('published_date')))   # 공부한 날짜 (없으면 게시일)
             .order_by('-day_key', '-published_date'))

    q = request.GET.get('q', '').strip()
    if q:
        posts = posts.filter(Q(title__icontains=q) | Q(text__icontains=q))
    page = Paginator(posts, PAGE_SIZE).get_page(request.GET.get('page'))
    items = attach_record_meta(page.object_list)
    days = []  # 날짜별 묶음 (최신 날짜가 위)
    for post in items:
        if not days or days[-1]['day'] != post.day:
            days.append({'day': post.day, 'posts': []})
        days[-1]['posts'].append(post)
    return render(request, 'blog/post_list.html', {
        'posts': items, 'days': days, 'page': page, 'total': page.paginator.count, 'q': q})

@login_required
def post_detail(request, pk):
    post = attach_record_meta([own_post_or_404(request, pk)])[0]
    return render(request, 'blog/post_detail.html', {'post': post, 'can_manage': True})

@login_required
def post_new(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.published_date = timezone.now()
            post.study_date = post.study_date or timezone.localdate()
            post.save()
            form.save_sessions(post)
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(initial={'title': default_title()}, user=request.user)
    return render(request, 'blog/post_edit.html', editor_context(request, form))

@login_required
def post_edit(request, pk):
    post = own_post_or_404(request, pk)
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post, user=request.user)
        if form.is_valid():
            form.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(instance=post, user=request.user)
    post.has_photo = has_photo(post)  # 수정 화면의 '지금 사진' 미리보기
    return render(request, 'blog/post_edit.html', editor_context(request, form, post))


@login_required
def record_sessions(request):
    """작성 · 수정 화면에서 날짜를 바꿀 때: 그날 본인 세션 묶음 (JSON). 다른 사람 세션은 나오지 않는다."""
    try:
        day = date_cls.fromisoformat(request.GET.get('date', ''))
    except ValueError:
        return JsonResponse({'detail': '날짜는 YYYY-MM-DD 형식이어야 해요.'}, status=400)
    groups = records.group_sessions(records.day_sessions(request.user, day))
    return JsonResponse({'date': day.isoformat(), 'groups': [
        {'key': g['key'], 'label': g['label'], 'focus_sec': g['focus_sec'], 'count': g['count']} for g in groups]})

@api_view(['GET'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def api_record_sessions(request):
    """GET /api/records/sessions/?date=YYYY-MM-DD — 앱 작성 · 수정 화면: 그날 본인 세션 묶음 (웹 record_sessions 와 같은 묶음).
    Token 필수, 다른 사람 세션은 나오지 않는다. date 가 없으면 오늘."""
    raw = request.query_params.get('date')
    try:
        day = date_cls.fromisoformat(raw) if raw else timezone.localdate()
    except ValueError:
        return Response({'date': ['날짜는 YYYY-MM-DD 형식이어야 해요.']}, status=400)
    groups = records.group_sessions(records.day_sessions(request.user, day))
    keys = ('ids', 'start', 'end', 'focus_sec', 'distracted_sec', 'count', 'label')
    return Response({'date': day.isoformat(), 'groups': [{k: g[k] for k in keys} for g in groups]})


@login_required
def post_delete(request, pk):
    post = own_post_or_404(request, pk)
    if request.method == "POST":
        post.delete()
        return redirect('post_list')
    return render(request, 'blog/post_confirm_delete.html', {'post': post})

def safe_next(request):
    """가입 뒤 돌아갈 주소 (친구 초대 링크 등). 다른 사이트 주소면 무시."""
    nxt = request.POST.get('next') or request.GET.get('next') or ''
    ok = url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return nxt if ok else ''


def signup(request):
    if request.method == "POST":
        form = SignupForm(request.POST)
        if form.is_valid():
            # 가입 즉시 사용 (관리자 승인 절차 없음) → 로그인 상태로 대시보드
            try:
                with transaction.atomic():
                    user = form.save()
                    Profile.objects.create(user=user, phone=form.cleaned_data['phone'])
            except IntegrityError:  # 동시에 같은 번호로 가입한 경우 (폼 검사와 저장 사이)
                form.add_error('phone', '이미 가입된 전화번호예요. 내 계정이라면 로그인해 주세요.')
            else:
                login(request, user, backend='django.contrib.auth.backends.ModelBackend')
                messages.success(request, f'{user.username} 님, 가입을 환영해요! PC 에서 Edge 를 켜고 측정을 시작해 보세요.')
                return redirect(safe_next(request) or 'dashboard')
    else:
        form = SignupForm()
    return render(request, 'registration/signup.html', {'form': form, 'next': safe_next(request)})

def js_test(request):
    return render(request, 'blog/js_test.html', {})

class IntruderImage(viewsets.ModelViewSet):
    """/api_root/Post/ — 스터디 기록 API (Edge UPLOAD_POSTS 게시 · 앱 기록 탭). 이름 · 주소 · 응답 형식은 예전 그대로.
    Token 필수, 본인 글만 조회 · 수정 · 삭제 (다른 사람 글은 404), 작성자는 항상 요청한 사용자."""
    queryset = Post.objects.all()  # 라우터 이름용. 실제 조회는 get_queryset (본인 글만)
    serializer_class = PostSerializer
    authentication_classes = [TokenAuthentication]  # /api-token-auth/ 로 받은 Token (Edge · 앱)
    permission_classes = [IsAuthenticated]

    def get_view_name(self):
        """API 화면(/api_root/Post/) 제목: 'Study Record List' · 'Study Record Instance'.
        클래스 이름 · 주소 · 응답은 그대로 두고 표시 이름만 바꾼다 (기본값은 클래스 이름 'Intruder Image')."""
        suffix = getattr(self, 'suffix', None)
        return f'Study Record {suffix}' if suffix else 'Study Record'

    def get_queryset(self):
        return Post.objects.filter(author=self.request.user).select_related('author').prefetch_related('sessions')

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)  # 본문에 author 를 보내도 무시 (다른 사람 이름으로 쓰기 방지)
