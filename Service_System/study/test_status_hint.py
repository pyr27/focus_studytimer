"""Edge 안내(hint) — PUT /api/status/ 로 받고 GET 에 보여 준다. 기존 필드는 그대로, 보내지 않으면 지운다."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from study.models import MeasureState

HINT = '얼굴을 알아보지 못하고 있어요 — 조명이 바뀌었다면 start_focus.bat --enroll 로 얼굴을 다시 등록해 보세요'
IDLE = {'state': 'IDLE', 'measuring': False, 'session_started_at': None, 'present_sec': 0, 'distracted_sec': 0,
        'focus_sec': 0}


class StatusHintTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('me', password='pw-me-12345')
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.user).key}')

    def test_hint_round_trip_and_existing_fields_kept(self):
        res = self.api.put('/api/status/', dict(IDLE, hint=HINT), format='json')
        self.assertEqual(200, res.status_code)
        body = self.api.get('/api/status/').json()
        self.assertEqual(HINT, body['hint'])
        for key in ('state', 'online', 'last_state', 'measuring', 'enabled', 'reported_at', 'session_started_at',
                    'present_sec', 'distracted_sec', 'focus_sec'):
            self.assertIn(key, body)

    def test_report_without_hint_clears_it(self):
        self.api.put('/api/status/', dict(IDLE, hint=HINT), format='json')
        self.api.put('/api/status/', IDLE, format='json')       # 예전 Edge · detect.py 처럼 hint 없이
        self.assertEqual('', self.api.get('/api/status/').json()['hint'])

    def test_offline_hides_hint(self):
        self.api.put('/api/status/', dict(IDLE, hint=HINT), format='json')
        MeasureState.objects.filter(user=self.user).update(reported_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual('', self.api.get('/api/status/').json()['hint'])

    def test_dashboard_shows_hint_note(self):
        self.client.login(username='me', password='pw-me-12345')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('st.hint', html)
