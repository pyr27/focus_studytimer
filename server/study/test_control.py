from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import MeasureState


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ControlStatusTest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.other = User.objects.create_user('other', password='pw-other-12345')

    def auth(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def report(self, **kw):
        body = {'state': 'PRESENT', 'measuring': True, 'session_started_at': timezone.now().isoformat(),
                'present_sec': 120, 'distracted_sec': 20, 'focus_sec': 100}
        body.update(kw)
        return self.client.put('/api/status/', body, format='json')

    def test_unauthenticated_401(self):
        for method, url in [('get', '/api/control/'), ('put', '/api/control/'),
                            ('get', '/api/status/'), ('put', '/api/status/')]:
            with self.subTest(method=method, url=url):
                res = getattr(self.client, method)(url, {}, format='json')
                self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_control_default_off_and_toggle(self):
        self.auth(self.me)
        res = self.client.get('/api/control/')
        self.assertEqual(res.status_code, 200)
        self.assertIs(res.data['enabled'], False)
        res = self.client.put('/api/control/', {'enabled': True}, format='json')
        self.assertIs(res.data['enabled'], True)
        self.assertIsNotNone(res.data['enabled_changed_at'])
        self.assertIs(self.client.get('/api/control/').data['enabled'], True)

    def test_control_requires_enabled(self):
        self.auth(self.me)
        self.assertEqual(self.client.put('/api/control/', {}, format='json').status_code, 400)
        self.assertEqual(self.client.put('/api/control/', {'enabled': 'maybe'}, format='json').status_code, 400)

    def test_control_and_status_are_per_user(self):
        self.auth(self.other)
        self.client.put('/api/control/', {'enabled': True}, format='json')
        self.report(state='DISTRACTED')
        self.auth(self.me)  # 타인의 값은 보이지도, 바뀌지도 않음
        self.assertIs(self.client.get('/api/control/').data['enabled'], False)
        self.assertEqual(self.client.get('/api/status/').data['state'], 'OFFLINE')
        self.client.put('/api/control/', {'enabled': False}, format='json')
        self.assertTrue(MeasureState.objects.get(user=self.other).enabled)
        self.assertEqual(MeasureState.objects.get(user=self.other).state, 'DISTRACTED')

    def test_status_report_and_read(self):
        self.auth(self.me)
        res = self.report()
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['state'], 'PRESENT')
        self.assertTrue(res.data['online'])
        self.assertTrue(res.data['measuring'])
        self.assertEqual((res.data['present_sec'], res.data['distracted_sec'], res.data['focus_sec']), (120, 20, 100))
        self.assertIsNotNone(res.data['reported_at'])
        self.assertEqual(self.client.get('/api/status/').data['state'], 'PRESENT')

    def test_offline_after_15_seconds(self):
        self.auth(self.me)
        self.report()
        later = timezone.now() + timedelta(seconds=16)
        with mock.patch('study.stats.timezone.now', return_value=later):
            res = self.client.get('/api/status/')
        self.assertEqual(res.data['state'], 'OFFLINE')
        self.assertFalse(res.data['online'])
        self.assertFalse(res.data['measuring'])
        self.assertEqual(res.data['last_state'], 'PRESENT')
        self.assertEqual(res.data['present_sec'], 0)
        with mock.patch('study.stats.timezone.now', return_value=timezone.now() + timedelta(seconds=14)):
            self.assertTrue(self.client.get('/api/status/').data['online'])

    def test_never_reported_is_offline(self):
        self.auth(self.me)
        res = self.client.get('/api/status/')
        self.assertEqual((res.data['state'], res.data['online'], res.data['reported_at']), ('OFFLINE', False, None))

    def test_idle_report_clears_session_values(self):
        self.auth(self.me)
        self.report()
        res = self.report(state='IDLE', present_sec=50, focus_sec=50, distracted_sec=0)
        self.assertEqual((res.data['state'], res.data['present_sec'], res.data['session_started_at']), ('IDLE', 0, None))

    def test_status_validation(self):
        self.auth(self.me)
        self.assertEqual(self.report(state='SLEEP').status_code, 400)
        self.assertEqual(self.report(distracted_sec=500).status_code, 400)
        self.assertEqual(self.client.put('/api/status/', {}, format='json').status_code, 400)
