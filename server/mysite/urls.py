from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from rest_framework.authtoken.views import obtain_auth_token
from study import web as study_web

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('django.contrib.auth.urls')),  # 추가: login/logout
    path('', include('blog.urls')),
    path('api-token-auth/', obtain_auth_token),
    path('api/', include('study.urls')),  # 세션 · 이벤트 · 집계 (Token 필수)
    path('dashboard/', study_web.dashboard, name='dashboard'),  # 웹 대시보드 (세션 로그인)
    path('dashboard/control/', study_web.control_toggle, name='dashboard-control'),  # 측정 시작/종료 버튼
]

urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)