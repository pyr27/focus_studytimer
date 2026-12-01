"""5단계 친구 랭킹 (#21): 나 + 수락된 친구만 · 표시 이름과 순공만 · 오늘/이번 주 · 캐시 · seed_demo."""
import io
import json
import uuid
from datetime import date, datetime, timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from study import ranking as ranking_mod
from study.models import Friendship, StudySession


def at(day, hour=10):
    return timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=hour))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RankingTest(TestCase):
    def setUp(self):
        cache.clear()
        self.u = {n: User.objects.create_user(n, password=f'pw-{n}-12345') for n in ('me', 'ann', 'bob', 'eve', 'pen')}
        self.today = timezone.localdate()
        self.friend('me', 'ann')
        self.friend('bob', 'me')
        Friendship.objects.create(requester=self.u['pen'], recipient=self.u['me'])  # 요청만 (친구 아님)
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.u["me"]).key}')

    def friend(self, a, b):
        Friendship.objects.create(requester=self.u[a], recipient=self.u[b], status=Friendship.ACCEPTED,
                                  accepted_at=timezone.now())

    def session(self, name, day, focus, hour=10):
        StudySession.objects.create(user=self.u[name], started_at=at(day, hour),
                                    ended_at=at(day, hour) + timedelta(seconds=focus), present_sec=focus,
                                    distracted_sec=0, client_uuid=uuid.uuid4())

    def get(self, period='day'):
        return self.api.get('/api/ranking/', {'period': period})

    def test_only_me_and_accepted_friends(self):
        self.session('me', self.today, 3600)
        self.session('ann', self.today, 7200)
        self.session('eve', self.today, 9999)   # 친구 아님
        self.session('pen', self.today, 8888)   # 요청만
        res = self.get()
        self.assertEqual(200, res.status_code)
        body = res.json()
        self.assertEqual(['ann', 'me', 'bob'], [e['display_name'] for e in body['entries']])
        self.assertEqual([7200, 3600, 0], [e['focus_sec'] for e in body['entries']])
        self.assertEqual([False, True, False], [e['me'] for e in body['entries']])
        self.assertEqual((2, 3), (body['my_rank'], body['total']))
        raw = json.dumps(body)
        for hidden in ('eve', 'pen', '9999', '8888'):
            self.assertNotIn(hidden, raw)

    def test_response_has_only_name_time_rank(self):
        self.session('ann', self.today, 100)
        body = self.get().json()
        self.assertEqual({'period', 'start', 'end', 'my_rank', 'total', 'entries'}, set(body))
        self.assertEqual({'rank', 'display_name', 'focus_sec', 'me'}, set(body['entries'][0]))
        self.assertNotIn(f'"{self.u["ann"].pk}"', json.dumps(body))

    def test_ties_share_rank(self):
        self.session('me', self.today, 600)
        self.session('ann', self.today, 600)
        ranks = [e['rank'] for e in self.get().json()['entries']]
        self.assertEqual([1, 1, 3], ranks)

    def test_day_vs_week(self):
        monday = self.today - timedelta(days=self.today.weekday())
        self.session('ann', monday, 1000, hour=8)
        self.session('ann', monday - timedelta(days=1), 5000)   # 지난주 일요일
        self.session('me', self.today, 300, hour=0)
        week = self.get('week').json()
        self.assertEqual(monday.isoformat(), week['start'])
        totals = {e['display_name']: e['focus_sec'] for e in week['entries']}
        self.assertEqual(1000, totals['ann'])                   # 지난주 일요일 5000 은 빠짐
        self.assertEqual(300, totals['me'])
        day = {e['display_name']: e['focus_sec'] for e in self.get('day').json()['entries']}
        self.assertEqual(1000 if self.today == monday else 0, day['ann'])

    def test_period_range(self):
        wed = date(2026, 12, 2)  # 수요일
        self.assertEqual((date(2026, 11, 30), wed), ranking_mod.period_range('week', wed))
        self.assertEqual((wed, wed), ranking_mod.period_range('day', wed))

    def test_bad_period_and_auth(self):
        self.assertEqual(400, self.get('month').status_code)
        self.assertEqual(401, APIClient().get('/api/ranking/').status_code)

    def test_cache_hit_and_invalidated_by_friend_session_or_unfriend(self):
        self.assertEqual('MISS', self.get()['X-Cache'])
        self.assertEqual('HIT', self.get()['X-Cache'])
        self.session('ann', self.today, 1234)                   # 친구의 새 세션 → 새 키
        res = self.get()
        self.assertEqual('MISS', res['X-Cache'])
        self.assertIn(1234, [e['focus_sec'] for e in res.json()['entries']])
        self.assertEqual('HIT', self.get()['X-Cache'])
        Friendship.objects.filter(requester=self.u['me'], recipient=self.u['ann']).delete()   # 친구 끊기
        res = self.get()
        self.assertEqual('MISS', res['X-Cache'])
        self.assertNotIn('ann', [e['display_name'] for e in res.json()['entries']])

    def test_friends_ranking_differs_per_viewer(self):
        """ann 의 랭킹에는 ann 의 친구(me)만 — me 의 다른 친구 bob 은 안 보임."""
        ann = APIClient()
        ann.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.u["ann"]).key}')
        names = [e['display_name'] for e in ann.get('/api/ranking/').json()['entries']]
        self.assertEqual(sorted(['ann', 'me']), sorted(names))

    def test_web_page(self):
        self.client.login(username='me', password='pw-me-12345')
        self.session('ann', self.today, 3600)
        res = self.client.get('/ranking/')
        self.assertContains(res, '친구 랭킹')
        self.assertContains(res, 'ann')
        self.assertContains(res, '1시간')
        self.assertNotContains(res, 'eve')
        self.assertContains(self.client.get('/ranking/?period=week'), '이번 주')
        self.client.logout()
        self.assertRedirects(self.client.get('/ranking/'), '/accounts/login/?next=/ranking/')


class SeedDemoTest(TestCase):
    def test_seed_creates_demo_data_and_is_idempotent(self):
        other = User.objects.create_user('real_user', password='x')
        out = io.StringIO()
        call_command('seed_demo', '--password', 'demo-pass-xyz', stdout=out)
        self.assertIn('demo-pass-xyz', out.getvalue())
        demo = User.objects.get(username='demo')
        self.assertTrue(self.client.login(username='demo', password='demo-pass-xyz'))
        self.assertEqual(5, User.objects.filter(username__startswith='demo').count())
        n = StudySession.objects.count()
        self.assertGreater(n, 20)
        self.assertFalse(StudySession.objects.filter(ended_at__gt=timezone.now()).exists())
        from study.friends import friend_ids
        self.assertEqual(3, len(friend_ids(demo)))
        self.assertTrue(Friendship.objects.filter(recipient=demo, status=Friendship.PENDING).exists())
        call_command('seed_demo', stdout=io.StringIO())       # 다시 실행 → 중복 없음, 비밀번호 유지
        self.assertEqual(n, StudySession.objects.count())
        self.assertTrue(self.client.login(username='demo', password='demo-pass-xyz'))
        self.assertFalse(StudySession.objects.filter(user=other).exists())   # 다른 사용자는 그대로
        self.assertFalse(Friendship.objects.filter(requester=other).exists())
        call_command('seed_demo', '--reset', stdout=io.StringIO())
        self.assertEqual(n, StudySession.objects.count())                     # 같은 규칙이라 같은 개수

    def test_random_password_printed(self):
        out = io.StringIO()
        call_command('seed_demo', stdout=out)
        line = [x for x in out.getvalue().splitlines() if x.startswith('로그인: demo / ')][0]
        password = line.split(' / ')[1].split()[0]
        self.assertGreaterEqual(len(password), 10)
        self.assertTrue(self.client.login(username='demo', password=password))
