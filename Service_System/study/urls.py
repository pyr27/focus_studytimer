from django.urls import include, path
from rest_framework import routers

from . import friends_api, views

router = routers.DefaultRouter()
router.register('sessions', views.StudySessionViewSet, basename='session')
router.register('events', views.FocusEventViewSet, basename='event')
router.register('notes', views.StudyNoteViewSet, basename='note')  # 공부 기록 (Token 필수)

urlpatterns = [
    path('stats/daily/', views.daily_stats, name='stats-daily'),
    path('stats/monthly/', views.monthly_stats, name='stats-monthly'),
    path('stats/grass/', views.grass_stats, name='stats-grass'),
    path('ranking/', views.ranking_view, name='ranking'),  # 친구 랭킹 (#21) ?period=day|week
    path('goal/', views.goal_view, name='goal'),          # 일일 목표 (#20)
    path('badges/', views.badges_view, name='badges'),    # 뱃지 (#20)
    path('control/', views.control, name='control'),      # 측정 시작/종료 {enabled}
    path('status/', views.status_view, name='status'),    # Edge 실시간 상태 보고 · 조회
    # 친구 (S4): 본인 관계만, 사용자 id · 전화번호는 응답에 없음
    path('friends/', friends_api.overview, name='api-friends'),
    path('friends/phone/', friends_api.my_phone, name='api-friends-phone'),
    path('friends/search/', friends_api.search, name='api-friends-search'),
    path('friends/requests/', friends_api.send_request, name='api-friends-request'),
    path('friends/requests/<int:pk>/<str:action>/', friends_api.respond, name='api-friends-respond'),
    path('friends/invites/', friends_api.create_invite, name='api-friends-invite'),
    path('friends/invites/<str:token>/', friends_api.invite_detail, name='api-friends-invite-detail'),
    path('friends/invites/<str:token>/accept/', friends_api.accept_invite, name='api-friends-invite-accept'),
    path('friends/<int:pk>/', friends_api.remove, name='api-friends-remove'),
    path('', include(router.urls)),
]
