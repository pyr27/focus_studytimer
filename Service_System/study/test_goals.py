"""6단계 일일 목표 · 뱃지 (#20): 목표 설정 · 조회 · 달성률, 서버 판정 뱃지, 대시보드 표시, 본인 것만."""
import io
import uuid
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from study import goals
from study.models import Badge, DailyGoal, StudySession


def at(day, hour=10):
    return timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=hour))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class GoalTestBase(TestCase):
    def setUp(self):
        self.me = User.objects.create_user('me', password='pw-me-12345')
        self.other = User.objects.create_user('other', password='pw-other-12345')
        self.today = timezone.localdate()
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.me).key}')

    def session(self, user, day, focus, hour=10):
        return StudySession.objects.create(user=user, started_at=at(day, hour),
                                           ended_at=at(day, hour) + timedelta(seconds=focus), present_sec=focus,
                                           distracted_sec=0, client_uuid=uuid.uuid4())


class GoalApiTest(GoalTestBase):
    def test_set_and_get_goal(self):
        body = self.api.get('/api/goal/').json()
        self.assertIsNone(body['goal_sec'])
        self.assertIsNone(body['rate'])
        self.session(self.me, self.today, 5400, hour=0)
        res = self.api.put('/api/goal/', {'daily_focus_sec': 7200}, format='json')
        self.assertEqual(200, res.status_code)
        body = res.json()
        self.assertEqual((7200, 5400, 0.75, False), (body['goal_sec'], body['focus_sec'], body['rate'], body['achieved']))
        self.assertEqual({'date', 'goal_sec', 'focus_sec', 'rate', 'achieved', 'streak'}, set(body))

    def test_goal_validation_and_clear(self):
        self.assertEqual(400, self.api.put('/api/goal/', {'daily_focus_sec': 60}, format='json').status_code)
        res = self.api.put('/api/goal/', {'daily_focus_sec': 20 * 3600}, format='json')
        self.assertIn('16시간', res.json()['daily_focus_sec'][0])
        self.assertEqual(400, self.api.put('/api/goal/', {'daily_focus_sec': 'abc'}, format='json').status_code)
        self.api.put('/api/goal/', {'daily_focus_sec': 3600}, format='json')
        res = self.api.put('/api/goal/', {'daily_focus_sec': None}, format='json')
        self.assertIsNone(res.json()['goal_sec'])

    def test_goal_history_per_day(self):
        DailyGoal.objects.create(user=self.me, date=self.today - timedelta(days=5), goal_sec=3600)
        DailyGoal.objects.create(user=self.me, date=self.today, goal_sec=7200)
        self.assertEqual(3600, goals.goal_for(self.me, self.today - timedelta(days=1)))
        self.assertEqual(7200, goals.goal_for(self.me, self.today))
        self.assertEqual(0, goals.goal_for(self.me, self.today - timedelta(days=9)))

    def test_only_own_goal_and_auth(self):
        DailyGoal.objects.create(user=self.other, date=self.today, goal_sec=9000)
        self.assertIsNone(self.api.get('/api/goal/').json()['goal_sec'])
        self.assertEqual(401, APIClient().get('/api/goal/').status_code)
        self.assertEqual(401, APIClient().get('/api/badges/').status_code)


class BadgeTest(GoalTestBase):
    def codes(self, user=None):
        return set(Badge.objects.filter(user=user or self.me).values_list('code', flat=True))

    def test_first_session_badge_from_signal(self):
        self.assertEqual(set(), self.codes())
        self.session(self.me, self.today, 60)
        self.assertEqual({'first_session'}, self.codes())

    def test_total_10_hours(self):
        for i in range(4):
            self.session(self.me, self.today - timedelta(days=i), 9000)   # 2.5h × 4 = 10h
        self.assertIn('total10h', self.codes())

    def test_streak_three_days(self):
        DailyGoal.objects.create(user=self.me, date=self.today - timedelta(days=10), goal_sec=3600)
        self.session(self.me, self.today - timedelta(days=3), 4000)
        self.session(self.me, self.today - timedelta(days=2), 3000)    # 못 채움 → 끊김
        self.session(self.me, self.today - timedelta(days=1), 4000)
        self.assertNotIn('streak3', self.codes())
        self.session(self.me, self.today, 3600, hour=0)
        self.assertNotIn('streak3', self.codes())                       # 아직 2일 연속
        self.session(self.me, self.today - timedelta(days=2), 700)       # 그날 합계 3700 ≥ 3600
        self.assertIn('streak3', self.codes())
        self.assertEqual(4, goals.current_streak(self.me))

    def test_streak_judged_by_goal_of_that_day_and_badge_kept(self):
        DailyGoal.objects.create(user=self.me, date=self.today - timedelta(days=5), goal_sec=1800)
        for i in (3, 2, 1):
            self.session(self.me, self.today - timedelta(days=i), 2000)
        self.assertIn('streak3', self.codes())
        goals.set_goal(self.me, 4 * 3600)                                # 오늘부터 목표를 올려도
        self.assertIn('streak3', self.codes())                           # 받은 뱃지는 유지
        self.assertEqual(3, goals.current_streak(self.me))               # 지난 날은 그때 목표(30분)로

    def test_badges_api_lists_all_with_state_only_mine(self):
        self.session(self.other, self.today, 40000)                       # 남은 뱃지 2개
        self.session(self.me, self.today, 60)
        body = self.api.get('/api/badges/').json()
        self.assertEqual(['first_session', 'streak3', 'total10h'], [b['code'] for b in body['badges']])
        self.assertEqual([True, False, False], [b['earned'] for b in body['badges']])
        self.assertEqual({'code', 'name', 'description', 'earned', 'earned_at'}, set(body['badges'][0]))
        self.assertIn('streak', body)

    def test_badge_failure_does_not_break_session_upload(self):
        token_client = self.api
        with mock.patch('study.goals.check_badges', side_effect=RuntimeError('boom')),                 self.assertLogs('study.signals', level='ERROR'):
            res = token_client.post('/api/sessions/', {
                'started_at': at(self.today, 0).isoformat(), 'ended_at': (at(self.today, 0) + timedelta(minutes=5)).isoformat(),
                'present_sec': 300, 'distracted_sec': 0, 'client_uuid': str(uuid.uuid4())}, format='json')
        self.assertEqual(201, res.status_code)


class DashboardGoalTest(GoalTestBase):
    def setUp(self):
        super().setUp()
        self.client.login(username='me', password='pw-me-12345')

    def test_ring_shows_focus_rate_without_goal(self):
        self.session(self.me, self.today, 3000, hour=0)
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('<small>집중도</small>', html)
        self.assertNotIn('<small>목표 달성</small>', html)

    def test_ring_shows_goal_rate_with_goal(self):
        self.session(self.me, self.today, 5400, hour=0)
        res = self.client.post('/dashboard/goal/', {'hours': 2, 'minutes': 0}, follow=True)
        self.assertContains(res, '일일 목표를 2시간 0분으로 정했어요')
        self.assertContains(res, '75%<small>목표 달성</small>')
        self.assertContains(res, '목표 2시간 중 1시간 30분')
        self.assertEqual(7200, goals.goal_for(self.me, self.today))
        res = self.client.post('/dashboard/goal/', {'hours': 1, 'minutes': 0}, follow=True)
        self.assertContains(res, '150%<small>목표 달성</small>')         # 넘게 해도 숫자는 실제 값
        self.assertContains(res, 'class="ring done"')

    def test_goal_form_validation_and_clear(self):
        res = self.client.post('/dashboard/goal/', {'hours': 0, 'minutes': 5}, follow=True)
        self.assertContains(res, '목표는 10분에서 16시간 사이')
        res = self.client.post('/dashboard/goal/', {'hours': 0, 'minutes': 0}, follow=True)
        self.assertContains(res, '일일 목표를 해제했어요')
        self.assertEqual(405, self.client.get('/dashboard/goal/').status_code)

    def test_badge_card(self):
        self.session(self.me, self.today, 60)
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('class="badge on"', html)
        self.assertIn('첫 측정', html)
        self.assertIn('3일 연속 목표 달성', html)

    def test_seed_demo_has_goals_and_badges(self):
        call_command('seed_demo', '--password', 'demo-pass-xyz', stdout=io.StringIO())
        demo = User.objects.get(username='demo')
        self.assertTrue(DailyGoal.objects.filter(user=demo).exists())
        self.assertIn('first_session', set(Badge.objects.filter(user=demo).values_list('code', flat=True)))
