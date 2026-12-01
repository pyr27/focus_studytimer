from django.urls import path, include
from rest_framework import routers
from . import views

router = routers.DefaultRouter()
router.register('Post', views.IntruderImage)

urlpatterns = [
    path('blog/', views.post_list, name='post_list'),  # 첫 화면(/)은 서비스 소개로 바뀜 → 목록은 /blog/
    path('post/<int:pk>/', views.post_detail, name='post_detail'),
    path('post/new/', views.post_new, name='post_new'),
    path('post/<int:pk>/edit/', views.post_edit, name='post_edit'),
    path('post/<int:pk>/delete/', views.post_delete, name='post_delete'),
    path('signup/', views.signup, name='signup'),
    path('js_test/', views.js_test, name='js_test'),
    path('api_root/', include(router.urls)),
]