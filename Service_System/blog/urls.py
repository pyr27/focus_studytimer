from django.urls import path, include
from django.views.generic import RedirectView
from rest_framework import routers
from . import views

router = routers.DefaultRouter()
router.register('Post', views.IntruderImage)

urlpatterns = [
    path('records/', views.post_list, name='post_list'),  # 스터디 기록 목록 (예전 블로그, url name 유지)
    path('blog/', RedirectView.as_view(pattern_name='post_list', query_string=True), name='blog_redirect'),  # 예전 주소 → /records/
    path('post/<int:pk>/', views.post_detail, name='post_detail'),
    path('post/new/', views.post_new, name='post_new'),
    path('records/sessions/', views.record_sessions, name='record_sessions'),  # 작성 화면: 그날 측정 구간 (JSON)
    path('post/<int:pk>/edit/', views.post_edit, name='post_edit'),
    path('post/<int:pk>/delete/', views.post_delete, name='post_delete'),
    path('signup/', views.signup, name='signup'),
    path('js_test/', views.js_test, name='js_test'),
    path('api_root/', include(router.urls)),
]