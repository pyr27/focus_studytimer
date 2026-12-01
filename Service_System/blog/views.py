from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from .models import Post, Profile
from .forms import PostForm, SignupForm
from rest_framework import viewsets
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from .serializers import PostSerializer
from study.stats import daily_focus_map

PAGE_SIZE = 12  # 스터디 기록 목록 한 페이지 카드 수
DEFAULT_IMAGE = Post._meta.get_field('image').default  # 사진 없이 만든 글(예전 API)의 기본값 → 썸네일 대신 자리표시


def post_day(post):
    """글을 쓴 날 (서버 시간대). 게시일이 없으면 작성일."""
    return timezone.localdate(post.published_date or post.created_date)


def has_photo(post):
    return bool(post.image) and post.image.name != DEFAULT_IMAGE


def attach_day_focus(posts):
    """각 글에 day(쓴 날) · day_focus(그날 작성자 순공 초, study.stats 일 집계) · has_photo 를 붙인다."""
    posts = list(posts)
    for post in posts:
        post.day = post_day(post)
        post.has_photo = has_photo(post)
    focus = daily_focus_map((post.author_id, post.day) for post in posts)
    for post in posts:
        post.day_focus = focus.get((post.author_id, post.day), 0.0)
    return posts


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
    posts = Post.objects.filter(
        author=request.user, published_date__lte=timezone.now()
    ).select_related('author').order_by('-published_date')

    q = request.GET.get('q', '').strip()
    if q:
        posts = posts.filter(Q(title__icontains=q) | Q(text__icontains=q))
    page = Paginator(posts, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'blog/post_list.html', {
        'posts': attach_day_focus(page.object_list), 'page': page, 'total': page.paginator.count, 'q': q})

@login_required
def post_detail(request, pk):
    post = attach_day_focus([own_post_or_404(request, pk)])[0]
    return render(request, 'blog/post_detail.html', {'post': post, 'can_manage': True})

@login_required
def post_new(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.published_date = timezone.now()
            post.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(initial={'title': default_title()})
    return render(request, 'blog/post_edit.html', {'form': form})

@login_required
def post_edit(request, pk):
    post = own_post_or_404(request, pk)
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            form.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(instance=post)
    post.has_photo = has_photo(post)  # 수정 화면의 '지금 사진' 미리보기
    return render(request, 'blog/post_edit.html', {'form': form, 'post': post})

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
        return Post.objects.filter(author=self.request.user).select_related('author')

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)  # 본문에 author 를 보내도 무시 (다른 사람 이름으로 쓰기 방지)
