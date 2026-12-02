"""1단계 용어 · 문구: '착석 시간', 로그인 · 회원가입 · 비밀번호 안내 · 오류 문구 한국어."""
from django.contrib.auth.models import User
from django.test import TestCase, override_settings


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class WordingTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')

    def test_dashboard_says_seated_time(self):
        self.client.login(username='me', password='pw-me-12345')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('착석 시간', html)
        self.assertNotIn('재석', html)
        self.assertIn('Edge(start_focus.bat)를 실행', html)

    def test_landing_says_seated_time(self):
        html = self.client.get('/').content.decode()
        self.assertIn('착석 시간', html)
        self.assertNotIn('재석', html)

    def test_login_korean(self):
        html = self.client.get('/accounts/login/').content.decode()
        self.assertIn('>아이디</label>', html)
        self.assertIn('>비밀번호</label>', html)
        self.assertNotIn('Username', html)
        self.assertNotIn('Password', html)
        res = self.client.post('/accounts/login/', {'username': 'me', 'password': 'wrong'})
        self.assertContains(res, '아이디 또는 비밀번호가 올바르지 않')
        self.assertNotContains(res, 'Please enter')

    def test_signup_korean_labels_help_and_errors(self):
        html = self.client.get('/signup/').content.decode()
        for text in ('>아이디</label>', '>비밀번호</label>', '>비밀번호 확인</label>', '>전화번호</label>', '150자 이하'):
            self.assertIn(text, html)
        for english in ('Username', 'Password', 'Required.', 'Your password', 'Enter the same'):
            self.assertNotIn(english, html)
        res = self.client.post('/signup/', {'username': 'me', 'password1': '123', 'password2': '1234',
                                            'phone': '010-1111-2222'})
        body = res.content.decode()
        self.assertNotIn('already exists', body)
        self.assertNotIn("didn't match", body)
        self.assertIn('이미', body)                 # 아이디 중복 (Django 한국어 번역)
        self.assertIn('비밀번호', body)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LiveLabelTest(TestCase):
    """상주 실행기: 대기 중에는 상태 보고(measuring=false)만 온다 → 'Edge 꺼짐' 이 아니라 '대기 중' / '카메라 켜는 중'."""

    def test_dashboard_has_waiting_labels(self):
        User.objects.create_user('me', password='pw-me-12345')
        self.client.login(username='me', password='pw-me-12345')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn("st.enabled ? '카메라 켜는 중…' : '대기 중'", html)
        self.assertNotIn('측정 대기', html)
