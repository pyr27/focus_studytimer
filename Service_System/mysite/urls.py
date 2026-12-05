from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views
from rest_framework.authtoken.views import obtain_auth_token
from blog.forms import LoginForm
from blog import views as blog_views
from study import web as study_web

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/login/', auth_views.LoginView.as_view(authentication_form=LoginForm), name='login'),  # 한국어 입력 이름
    path('accounts/', include('django.contrib.auth.urls')),  # 추가: login/logout
    path('', study_web.landing, name='home'),  # 첫 화면: 서비스 소개 (로그인 상태면 /dashboard/)
    path('', include('blog.urls')),  # 스터디 기록 목록 /records/ (/blog/ → /records/), 글 · 회원가입 · /api_root/ 주소는 그대로
    path('api-token-auth/', obtain_auth_token),
    path('api/records/sessions/', blog_views.api_record_sessions, name='api-record-sessions'),  # 앱 기록 작성: 그날 측정 구간 묶음
    path('api/', include('study.urls')),  # 세션 · 이벤트 · 집계 (Token 필수)
    path('dashboard/', study_web.dashboard, name='dashboard'),  # 웹 대시보드 (세션 로그인)
    path('dashboard/control/', study_web.control_toggle, name='dashboard-control'),  # 측정 시작/종료 버튼
    path('dashboard/goal/', study_web.goal_update, name='dashboard-goal'),  # 일일 목표 (#20)
    path('ranking/', study_web.ranking_page, name='ranking'),  # 친구 랭킹 (#21)
    path('friends/', study_web.friends_page, name='friends'),  # 친구 (S4)
    path('friends/invite/<str:token>/', study_web.friend_invite, name='friend-invite'),  # 초대 링크
    path('friends/<str:action>/', study_web.friends_action, name='friends-action'),
    path('friends/<int:pk>/<str:action>/', study_web.friends_action, name='friends-item-action'),
]

urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)