from django.urls import include, path
from rest_framework import routers

from . import views

router = routers.DefaultRouter()
router.register('sessions', views.StudySessionViewSet, basename='session')
router.register('events', views.FocusEventViewSet, basename='event')

urlpatterns = [
    path('stats/daily/', views.daily_stats, name='stats-daily'),
    path('', include(router.urls)),
]
