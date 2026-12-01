from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from .models import Post, Profile
from .forms import PostForm, SignupForm
from rest_framework import viewsets
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.exceptions import ValidationError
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


def can_manage(user, post):
    # 게시자 본인 또는 관리자만 수정/삭제 가능
    return user.is_authenticated and (user == post.author or user.is_staff)


def post_list(request):
    posts = Post.objects.filter(
        published_date__lte=timezone.now()
    ).select_related('author').order_by('-published_date')

    q = request.GET.get('q', '').strip()
    if q:
        posts = posts.filter(
            Q(title__icontains=q) | Q(text__icontains=q) | Q(author__username__icontains=q)
        )
    page = Paginator(posts, PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'blog/post_list.html', {
        'posts': attach_day_focus(page.object_list), 'page': page, 'total': page.paginator.count, 'q': q})

def post_detail(request, pk):
    post = attach_day_focus([get_object_or_404(Post, pk=pk)])[0]
    return render(request, 'blog/post_detail.html', {
        'post': post,
        'can_manage': can_manage(request.user, post),
    })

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
    post = get_object_or_404(Post, pk=pk)
    if not can_manage(request.user, post):
        raise PermissionDenied
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            form.save()  # 관리자가 수정해도 원래 게시자는 유지
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(instance=post)
    post.has_photo = has_photo(post)  # 수정 화면의 '지금 사진' 미리보기
    return render(request, 'blog/post_edit.html', {'form': form, 'post': post})

@login_required
def post_delete(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if not can_manage(request.user, post):
        raise PermissionDenied
    if request.method == "POST":
        post.delete()
        return redirect('post_list')
    return render(request, 'blog/post_confirm_delete.html', {'post': post})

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
                return redirect('dashboard')
    else:
        form = SignupForm()
    return render(request, 'registration/signup.html', {'form': form})

def js_test(request):
    return render(request, 'blog/js_test.html', {})

class IntruderImage(viewsets.ModelViewSet):
    queryset = Post.objects.all()
    serializer_class = PostSerializer
    # YOLO Edge Client는 /api-token-auth/ 로 받은 토큰(Authorization: Token ...)으로 인증
    authentication_classes = [TokenAuthentication, SessionAuthentication]

    def get_view_name(self):
        """API 화면(/api_root/Post/) 제목: 'Study Record List' · 'Study Record Instance'.
        클래스 이름 · 주소 · 응답은 그대로 두고 표시 이름만 바꾼다 (기본값은 클래스 이름 'Intruder Image')."""
        suffix = getattr(self, 'suffix', None)
        return f'Study Record {suffix}' if suffix else 'Study Record'

    def perform_create(self, serializer):
        if self.request.user.is_authenticated:
            serializer.save(author=self.request.user)  # 토큰/세션 사용자를 게시자로 지정
        elif 'author' in serializer.validated_data:
            serializer.save()  # 기존 Android 클라이언트처럼 author id를 직접 보낸 경우
        else:
            raise ValidationError({'author': '인증 토큰 또는 author 값이 필요합니다.'})
