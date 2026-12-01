import uuid
from datetime import datetime, timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import FocusEvent, StudySession


def aware(y, mo, d, h, mi=0):
    return timezone.make_aware(datetime(y, mo, d, h, mi))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])  # 테스트 속도용
class StudyAPITestBase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.other = User.objects.create_user('other', password='pw-other-12345')

    def setUp(self):
        cache.clear()  # 집계 캐시가 테스트 사이에 남지 않게
        self.auth(self.me)

    def auth(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def session_body(self, **kw):
        start = kw.pop('start', timezone.now() - timedelta(hours=1))
        body = {'client_uuid': str(uuid.uuid4()), 'started_at': start.isoformat(),
                'ended_at': (start + timedelta(minutes=50)).isoformat(),
                'present_sec': 3000, 'distracted_sec': 600}
        body.update(kw)
        return body

    def make_session(self, user, start, present, distracted):
        return StudySession.objects.create(user=user, started_at=start, ended_at=start + timedelta(seconds=present),
                                           present_sec=present, distracted_sec=distracted, client_uuid=uuid.uuid4())


class AuthTest(StudyAPITestBase):
    def test_unauthenticated_401(self):
        self.client.credentials()
        for method, url in [('get', '/api/sessions/'), ('post', '/api/sessions/'), ('get', '/api/events/'),
                            ('post', '/api/events/'), ('get', '/api/stats/daily/')]:
            with self.subTest(method=method, url=url):
                res = getattr(self.client, method)(url, {}, format='json')
                self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_token_401(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token nope')
        self.assertEqual(self.client.get('/api/sessions/').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_blog_api_requires_token_and_token_auth_unchanged(self):
        self.assertEqual(self.client.get('/api_root/Post/').status_code, status.HTTP_200_OK)  # Token 있음
        self.client.credentials()
        self.assertEqual(self.client.get('/api_root/Post/').status_code, status.HTTP_401_UNAUTHORIZED)
        res = self.client.post('/api-token-auth/', {'username': 'me', 'password': 'pw-me-12345'})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('token', res.data)


class SessionTest(StudyAPITestBase):
    def test_create_sets_user_and_computes_focus(self):
        body = self.session_body(focus_sec=99999, user=self.other.id)  # 본문의 user / focus_sec 는 무시
        res = self.client.post('/api/sessions/', body, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        s = StudySession.objects.get()
        self.assertEqual(s.user, self.me)
        self.assertEqual(s.focus_sec, 2400)
        self.assertEqual(res.data['focus_sec'], 2400)
        self.assertEqual(res.data['focus_rate'], 0.8)

    def test_fractional_seconds_are_rounded(self):
        body = self.session_body(start=timezone.now(), present_sec=11.7, distracted_sec=2.9)  # 자정 직후에도 '오늘'
        res = self.client.post('/api/sessions/', body, format='json')
        self.assertEqual(res.data['focus_sec'], 8.8)
        self.assertEqual(self.client.get('/api/stats/daily/').data['focus_sec'], 8.8)

    def test_duplicate_client_uuid_returns_existing(self):
        body = self.session_body()
        first = self.client.post('/api/sessions/', body, format='json')
        second = self.client.post('/api/sessions/', body, format='json')
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data['id'], second.data['id'])
        self.assertEqual(StudySession.objects.count(), 1)

    def test_client_uuid_of_other_user_rejected(self):
        body = self.session_body()
        self.client.post('/api/sessions/', body, format='json')
        self.auth(self.other)
        res = self.client.post('/api/sessions/', body, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(StudySession.objects.count(), 1)

    def test_validation(self):
        start = timezone.now()
        bad_time = self.session_body(start=start, ended_at=(start - timedelta(seconds=1)).isoformat())
        bad_sec = self.session_body(distracted_sec=4000)
        missing = self.session_body()
        del missing['client_uuid']
        for body in (bad_time, bad_sec, missing):
            self.assertEqual(self.client.post('/api/sessions/', body, format='json').status_code, 400)

    def test_others_session_404_and_list_only_mine(self):
        mine = self.make_session(self.me, timezone.now(), 100, 0)
        theirs = self.make_session(self.other, timezone.now(), 100, 0)
        self.assertEqual(self.client.get(f'/api/sessions/{mine.id}/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(f'/api/sessions/{theirs.id}/').status_code, status.HTTP_404_NOT_FOUND)
        ids = [s['id'] for s in self.client.get('/api/sessions/').data]
        self.assertEqual(ids, [mine.id])

    def test_list_date_filter(self):
        today = timezone.localdate()
        noon = timezone.make_aware(datetime.combine(today, datetime.min.time()) + timedelta(hours=12))
        a = self.make_session(self.me, noon, 100, 0)
        self.make_session(self.me, noon - timedelta(days=1), 100, 0)
        ids = [s['id'] for s in self.client.get('/api/sessions/', {'date': today.isoformat()}).data]
        self.assertEqual(ids, [a.id])
        self.assertEqual(self.client.get('/api/sessions/', {'date': 'bad'}).status_code, 400)


class EventTest(StudyAPITestBase):
    def test_create_and_link_to_existing_session(self):
        s = self.make_session(self.me, timezone.now(), 100, 0)
        res = self.client.post('/api/events/', {'type': 'present_start', 'at': timezone.now().isoformat(),
                                                'session_uuid': str(s.client_uuid), 'user': self.other.id},
                               format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        ev = FocusEvent.objects.get()
        self.assertEqual((ev.user, ev.session), (self.me, s))
        self.assertEqual(res.data['session'], s.id)

    def test_events_before_session_are_linked_when_session_arrives(self):
        body = self.session_body()
        for t in ('present_start', 'distracted_start', 'distracted_end'):
            self.client.post('/api/events/', {'type': t, 'at': timezone.now().isoformat(),
                                              'session_uuid': body['client_uuid']}, format='json')
        self.assertEqual(FocusEvent.objects.filter(session__isnull=True).count(), 3)
        sid = self.client.post('/api/sessions/', body, format='json').data['id']
        self.assertEqual(FocusEvent.objects.filter(session_id=sid).count(), 3)

    def test_other_users_session_uuid_not_linked(self):
        theirs = self.make_session(self.other, timezone.now(), 100, 0)
        self.client.post('/api/events/', {'type': 'present_start', 'at': timezone.now().isoformat(),
                                          'session_uuid': str(theirs.client_uuid)}, format='json')
        self.assertIsNone(FocusEvent.objects.get().session)

    def test_resent_event_is_not_duplicated(self):
        """E4 오프라인 큐 재전송: 같은 (session_uuid, type, at) 은 1건만, 두 번째는 200 + 같은 id."""
        body = {'type': 'present_start', 'at': timezone.now().isoformat(), 'session_uuid': str(uuid.uuid4())}
        first = self.client.post('/api/events/', body, format='json')
        again = self.client.post('/api/events/', body, format='json')
        self.assertEqual((first.status_code, again.status_code), (status.HTTP_201_CREATED, status.HTTP_200_OK))
        self.assertEqual(first.data['id'], again.data['id'])
        self.assertEqual(FocusEvent.objects.count(), 1)
        self.auth(self.other)  # 다른 사용자는 별개
        self.assertEqual(self.client.post('/api/events/', body, format='json').status_code, status.HTTP_201_CREATED)

    def test_invalid_type_400(self):
        res = self.client.post('/api/events/', {'type': 'sleep', 'at': timezone.now().isoformat()}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_others_event_404(self):
        theirs = FocusEvent.objects.create(user=self.other, type='present_start', at=timezone.now())
        self.assertEqual(self.client.get(f'/api/events/{theirs.id}/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get('/api/events/').data, [])


class DailyStatsTest(StudyAPITestBase):
    def test_daily_sums_only_my_sessions_of_that_day(self):
        self.make_session(self.me, aware(2026, 11, 28, 9), 3600, 600)
        self.make_session(self.me, aware(2026, 11, 28, 14), 1800, 0)
        self.make_session(self.me, aware(2026, 11, 27, 23, 30), 1000, 0)   # 전날
        self.make_session(self.other, aware(2026, 11, 28, 10), 5000, 0)   # 타인
        res = self.client.get('/api/stats/daily/', {'date': '2026-11-28'})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data, {'date': '2026-11-28', 'present_sec': 5400, 'distracted_sec': 600,
                                    'focus_sec': 4800, 'sessions': 2, 'focus_rate': round(4800 / 5400, 4)})

    def test_daily_defaults_to_today_and_empty_is_zero(self):
        res = self.client.get('/api/stats/daily/')
        self.assertEqual(res.data['date'], timezone.localdate().isoformat())
        self.assertEqual((res.data['present_sec'], res.data['sessions'], res.data['focus_rate']), (0.0, 0, 0.0))

    def test_daily_today_via_api_post(self):
        self.client.post('/api/sessions/', self.session_body(start=timezone.now()), format='json')
        res = self.client.get('/api/stats/daily/')
        self.assertEqual((res.data['focus_sec'], res.data['sessions']), (2400, 1))
