from django.urls import include, path
from rest_framework import routers

from . import views

router = routers.DefaultRouter()
router.register('sessions', views.StudySessionViewSet, basename='session')
router.register('events', views.FocusEventViewSet, basename='event')
router.register('notes', views.StudyNoteViewSet, basename='note')  # 공부 기록 (Token 필수)

urlpatterns = [
    path('stats/daily/', views.daily_stats, name='stats-daily'),
    path('stats/monthly/', views.monthly_stats, name='stats-monthly'),
    path('control/', views.control, name='control'),      # 측정 시작/종료 {enabled}
    path('status/', views.status_view, name='status'),    # Edge 실시간 상태 보고 · 조회
    path('', include(router.urls)),
]
