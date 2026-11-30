"""S2 일/월 집계 API + 캐시 테스트."""
import uuid
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from . import stats
from .models import StudySession


def aware(y, mo, d, h, mi=0):
    return timezone.make_aware(datetime(y, mo, d, h, mi))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class StatsTestBase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.other = User.objects.create_user('other', password='pw-other-12345')

    def setUp(self):
        cache.clear()
        self.auth(self.me)

    def auth(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def make_session(self, user, start, present, distracted=0):
        return StudySession.objects.create(user=user, started_at=start, ended_at=start + timedelta(seconds=present),
                                           present_sec=present, distracted_sec=distracted, client_uuid=uuid.uuid4())

    def post_session(self, start, present=3000, distracted=600):
        return self.client.post('/api/sessions/', {
            'client_uuid': str(uuid.uuid4()), 'started_at': start.isoformat(),
            'ended_at': (start + timedelta(seconds=present)).isoformat(),
            'present_sec': present, 'distracted_sec': distracted}, format='json')


class MonthlyStatsTest(StatsTestBase):
    def test_requires_token(self):
        self.client.credentials()
        self.assertEqual(self.client.get('/api/stats/monthly/').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_days_of_month_with_my_focus_only(self):
        self.make_session(self.me, aware(2026, 12, 3, 9), 3600, 600)       # 3일: 3000
        self.make_session(self.me, aware(2026, 12, 3, 20), 1000, 0)        # 3일: +1000
        self.make_session(self.me, aware(2026, 12, 31, 23, 50), 500, 100)  # 31일 (서버 시간대)
        self.make_session(self.me, aware(2026, 11, 30, 23, 0), 9999, 0)    # 지난달 → 제외
        self.make_session(self.me, aware(2027, 1, 1, 0, 10), 7777, 0)      # 다음 달 → 제외
        self.make_session(self.other, aware(2026, 12, 3, 10), 5000, 0)     # 타인 → 제외
        res = self.client.get('/api/stats/monthly/', {'month': '2026-12'})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        d = res.data
        self.assertEqual(d['month'], '2026-12')
        self.assertEqual(len(d['days']), 31)
        self.assertEqual(d['days'][0], {'date': '2026-12-01', 'focus_sec': 0.0, 'present_sec': 0.0,
                                        'distracted_sec': 0.0, 'sessions': 0})
        self.assertEqual(d['days'][2], {'date': '2026-12-03', 'focus_sec': 4000.0, 'present_sec': 4600.0,
                                        'distracted_sec': 600.0, 'sessions': 2})
        self.assertEqual(d['days'][30]['focus_sec'], 400.0)
        self.assertEqual((d['total_focus_sec'], d['max_focus_sec'], d['active_days']), (4400.0, 4000.0, 2))

    def test_february_and_default_month(self):
        res = self.client.get('/api/stats/monthly/', {'month': '2028-02'})
        self.assertEqual(len(res.data['days']), 29)  # 윤년
        res = self.client.get('/api/stats/monthly/')
        self.assertEqual(res.data['month'], timezone.localdate().strftime('%Y-%m'))

    def test_bad_month_400(self):
        for bad in ('2026-13', '2026/12', '12-2026', 'abc', '2026-1'):
            res = self.client.get('/api/stats/monthly/', {'month': bad})
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad)
            self.assertIn('month', res.data)


class StatsCacheTest(StatsTestBase):
    def test_monthly_miss_then_hit(self):
        self.make_session(self.me, aware(2026, 12, 3, 9), 3600, 600)
        first = self.client.get('/api/stats/monthly/', {'month': '2026-12'})
        self.assertEqual(first['X-Cache'], 'MISS')
        with self.assertNumQueries(1):  # 토큰 확인 1번뿐, 집계 쿼리 없음
            second = self.client.get('/api/stats/monthly/', {'month': '2026-12'})
        self.assertEqual(second['X-Cache'], 'HIT')
        self.assertEqual(first.data, second.data)
        self.assertEqual(self.client.get('/api/stats/monthly/', {'month': '2026-11'})['X-Cache'], 'MISS')  # 다른 달

    def test_session_create_invalidates_only_that_user(self):
        start = timezone.now()
        self.client.get('/api/stats/monthly/')
        self.client.get('/api/stats/daily/')
        self.auth(self.other)
        self.client.get('/api/stats/monthly/')
        self.assertEqual(self.client.get('/api/stats/monthly/')['X-Cache'], 'HIT')

        self.auth(self.me)
        self.assertEqual(self.post_session(start).status_code, status.HTTP_201_CREATED)
        res = self.client.get('/api/stats/monthly/')
        self.assertEqual(res['X-Cache'], 'MISS')                        # 무효화됨 → 새 값
        self.assertEqual(res.data['total_focus_sec'], 2400.0)
        daily = self.client.get('/api/stats/daily/')
        self.assertEqual((daily['X-Cache'], daily.data['focus_sec']), ('MISS', 2400.0))

        self.auth(self.other)                                           # 타인 캐시는 그대로
        res = self.client.get('/api/stats/monthly/')
        self.assertEqual((res['X-Cache'], res.data['total_focus_sec']), ('HIT', 0.0))

    def test_cached_value_never_leaks_to_other_user(self):
        self.make_session(self.me, aware(2026, 12, 3, 9), 3600, 600)
        self.assertEqual(self.client.get('/api/stats/monthly/', {'month': '2026-12'}).data['total_focus_sec'], 3000)
        self.auth(self.other)
        res = self.client.get('/api/stats/monthly/', {'month': '2026-12'})
        self.assertEqual((res['X-Cache'], res.data['total_focus_sec']), ('MISS', 0.0))

    def test_resent_same_session_keeps_correct_total(self):
        start = timezone.now()
        body = {'client_uuid': str(uuid.uuid4()), 'started_at': start.isoformat(),
                'ended_at': (start + timedelta(seconds=100)).isoformat(), 'present_sec': 100, 'distracted_sec': 0}
        self.client.post('/api/sessions/', body, format='json')
        self.client.post('/api/sessions/', body, format='json')  # Edge 오프라인 큐 재전송
        self.assertEqual(self.client.get('/api/stats/monthly/').data['total_focus_sec'], 100.0)

    def test_admin_delete_also_invalidates(self):
        s = self.make_session(self.me, timezone.now(), 1000)
        self.assertEqual(self.client.get('/api/stats/daily/').data['focus_sec'], 1000)
        s.delete()
        res = self.client.get('/api/stats/daily/')
        self.assertEqual((res['X-Cache'], res.data['focus_sec']), ('MISS', 0.0))

    def test_cache_timeout_is_60s(self):
        self.assertEqual(stats.STATS_CACHE_SEC, 60)
        with mock.patch.object(stats.cache, 'set', wraps=stats.cache.set) as setter:
            self.client.get('/api/stats/monthly/')
        timeouts = [c.args[2] for c in setter.call_args_list if ':monthly:' in c.args[0]]
        self.assertEqual(timeouts, [60])
