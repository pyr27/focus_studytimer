import uuid
from datetime import datetime, timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import StudySession
from .templatetags.study_extras import duration, minutes


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DashboardTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.other = User.objects.create_user('other', password='pw-other-12345')

    def session(self, user, start, present, distracted):
        return StudySession.objects.create(user=user, started_at=start, ended_at=start + timedelta(seconds=present),
                                           present_sec=present, distracted_sec=distracted, client_uuid=uuid.uuid4())

    def noon(self, days_ago=0):
        day = timezone.localdate() - timedelta(days=days_ago)
        return timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=12))

    def test_requires_login(self):
        res = self.client.get('/dashboard/')
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res['Location'].startswith('/accounts/login/?next=/dashboard/'))

    def test_shows_only_my_today_stats_and_recent_sessions(self):
        self.session(self.me, self.noon(), 3600, 600)               # 오늘: 순공 50분
        self.session(self.me, self.noon(1), 1800, 0)                # 어제 (최근 목록에는 나옴)
        self.session(self.other, self.noon(), 7200, 0)              # 타인
        self.client.force_login(self.me)
        res = self.client.get('/dashboard/')
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'study/dashboard.html')
        s = res.context['summary']
        self.assertEqual((s['present_sec'], s['distracted_sec'], s['focus_sec'], s['sessions']), (3600, 600, 3000, 1))
        self.assertEqual(res.context['focus_pct'], 83)
        self.assertEqual(len(res.context['sessions']), 2)
        self.assertTrue(all(x.user == self.me for x in res.context['sessions']))
        html = res.content.decode()
        self.assertIn('오늘의 Focus', html)
        self.assertIn('50분', html)          # 순공 duration
        self.assertIn('딴짓 10분', html)     # 세션 딴짓 pill
        # 타인 세션(2시간) 미노출 (목표 선택 상자의 '2시간' 옵션은 상관없음)
        self.assertNotIn('<b>2시간</b>', html)

    def test_empty_state(self):
        self.client.force_login(self.me)
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('아직 기록 없음', html)
        self.assertIn('아직 저장된 세션이 없어요', html)

    def test_date_param_and_invalid_date(self):
        self.session(self.me, self.noon(1), 1800, 0)
        self.client.force_login(self.me)
        day = (timezone.localdate() - timedelta(days=1)).isoformat()
        res = self.client.get('/dashboard/', {'date': day})
        self.assertEqual(res.context['summary']['sessions'], 1)
        self.assertFalse(res.context['is_today'])
        res = self.client.get('/dashboard/', {'date': 'nope'})  # 잘못된 값은 오늘로
        self.assertTrue(res.context['is_today'])

    def test_filters(self):
        self.assertEqual(duration(3900), '1시간 5분')
        self.assertEqual(duration(40), '40초')
        self.assertEqual(minutes(3120), '52분')
        self.assertEqual(minutes(None), '0초')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DashboardControlTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.other = User.objects.create_user('other', password='pw-other-12345')

    def test_toggle_requires_login_and_post(self):
        res = self.client.post('/dashboard/control/', {'enabled': '1'})
        self.assertEqual(res.status_code, 302)
        self.assertIn('/accounts/login/', res['Location'])
        self.client.force_login(self.me)
        self.assertEqual(self.client.get('/dashboard/control/').status_code, 405)

    def test_toggle_on_off_only_mine(self):
        from .models import MeasureState
        self.client.force_login(self.me)
        res = self.client.post('/dashboard/control/', {'enabled': '1'})
        self.assertRedirects(res, '/dashboard/')
        self.assertTrue(MeasureState.objects.get(user=self.me).enabled)
        self.assertFalse(MeasureState.for_user(self.other).enabled)
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('카메라 측정 ON', html)
        self.assertIn('aria-checked="true"', html)
        self.client.post('/dashboard/control/', {'enabled': '0'})
        self.assertFalse(MeasureState.objects.get(user=self.me).enabled)
        self.assertIn('카메라 측정 OFF', self.client.get('/dashboard/').content.decode())

    def test_warns_when_measuring_on_but_edge_offline(self):
        from .models import MeasureState
        warn = 'Edge 가 꺼져 있어 측정되지 않아요. PC 에서 start_focus.bat 을 실행하세요'
        self.client.force_login(self.me)
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('id="edge-off" role="alert" hidden', html)                 # 측정 OFF → 숨김
        self.client.post('/dashboard/control/', {'enabled': '1'})                # Edge 보고 없음 = OFFLINE
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn(f'id="edge-off" role="alert">⚠ {warn}', html)              # 켜자마자 보임
        m = MeasureState.objects.get(user=self.me)
        m.reported_at, m.state = timezone.now(), 'IDLE'                         # Edge 가 보고 중 (온라인)
        m.save()
        self.assertIn('id="edge-off" role="alert" hidden', self.client.get('/dashboard/').content.decode())
        m.reported_at = timezone.now() - timedelta(seconds=16)                   # 15초 넘게 보고 없음
        m.save()
        self.assertIn(f'role="alert">⚠ {warn}', self.client.get('/dashboard/').content.decode())

    def test_dashboard_embeds_live_status_and_session_auth_can_read_status_api(self):
        self.client.force_login(self.me)
        res = self.client.get('/dashboard/')
        self.assertEqual(res.context['live']['state'], 'OFFLINE')
        self.assertIn('id="live-init"', res.content.decode())
        self.assertEqual(self.client.get('/api/status/').status_code, 200)  # 페이지 JS 가 세션 쿠키로 조회
