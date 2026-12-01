"""웹 첫 화면 · 진입 경로 테스트.

- 비로그인 / → 서비스 소개, 로그인 상태 / → /dashboard/
- 스터디 기록 목록은 /records/ (url name post_list 유지, /blog/ → /records/), 로그인 · 회원가입 뒤 /dashboard/, 로그아웃 뒤 /
- Edge · Android 가 쓰는 주소(/api-token-auth/, /api_root/Post/, /api/…)와 글 작성 · 수정 · 삭제 주소는 그대로
"""
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token

from blog.models import Post


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LandingTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')

    def test_anonymous_sees_intro(self):
        res = self.client.get('/')
        self.assertEqual(200, res.status_code)
        self.assertTemplateUsed(res, 'study/landing.html')
        self.assertContains(res, 'Focus</b> — 카메라가 재는 순공타이머')
        for step in ('Edge 실행', '앱 · 웹에서 측정 시작', '순공시간 확인'):
            self.assertContains(res, step)
        self.assertContains(res, 'href="/accounts/login/"')
        self.assertContains(res, 'href="/signup/"')
        self.assertContains(res, '--navy:#5B5BD6')  # 대시보드와 같은 인디고 톤

    def test_logged_in_goes_to_dashboard(self):
        self.client.login(username='me', password='pw-me-12345')
        self.assertRedirects(self.client.get('/'), '/dashboard/')

    def test_login_redirects_to_dashboard(self):
        res = self.client.post('/accounts/login/', {'username': 'me', 'password': 'pw-me-12345'})
        self.assertRedirects(res, '/dashboard/')

    def test_login_keeps_next(self):
        res = self.client.post('/accounts/login/?next=/post/new/',
                               {'username': 'me', 'password': 'pw-me-12345', 'next': '/post/new/'})
        self.assertRedirects(res, '/post/new/')

    def test_logout_returns_to_intro(self):
        self.client.login(username='me', password='pw-me-12345')
        self.assertRedirects(self.client.post('/accounts/logout/'), '/')

    def test_signup_goes_to_dashboard_then_login_until_approved(self):
        res = self.client.post('/signup/', {'username': 'newbie', 'password1': 'Str0ng!pass',
                                            'password2': 'Str0ng!pass', 'phone': '010-1234-5678'})
        self.assertRedirects(res, '/dashboard/', fetch_redirect_response=False)
        res = self.client.get('/dashboard/', follow=True)  # 승인 전(비활성) → 로그인 화면 + 안내
        self.assertEqual('/accounts/login/?next=/dashboard/', res.redirect_chain[-1][0])
        self.assertContains(res, '관리자 승인')

    def test_login_and_signup_use_focus_style(self):
        for url in ('/accounts/login/', '/signup/'):
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertTemplateUsed(res, 'study/focus_base.html')
                self.assertContains(res, '--navy:#5B5BD6')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BlogMovedTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.post = Post.objects.create(author=cls.me, title='블로그 글', text='본문', published_date=timezone.now())

    def test_records_list_and_old_blog_redirect(self):
        self.assertEqual('/records/', reverse('post_list'))
        self.assertRedirects(self.client.get('/blog/?q=x'), '/records/?q=x')
        res = self.client.get('/records/')
        self.assertEqual(200, res.status_code)
        self.assertTemplateUsed(res, 'blog/post_list.html')
        self.assertContains(res, '블로그 글')

    def test_dashboard_blog_button_links_blog(self):
        self.client.login(username='me', password='pw-me-12345')
        self.assertContains(self.client.get('/dashboard/'), 'href="/records/"')

    def test_post_pages_unchanged(self):
        self.client.login(username='me', password='pw-me-12345')
        pk = self.post.pk
        self.assertEqual(200, self.client.get(f'/post/{pk}/').status_code)
        self.assertEqual(200, self.client.get('/post/new/').status_code)
        self.assertEqual(200, self.client.get(f'/post/{pk}/edit/').status_code)
        self.assertRedirects(self.client.post(f'/post/{pk}/delete/'), '/records/')
        self.assertFalse(Post.objects.filter(pk=pk).exists())


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ApiAddressesUnchangedTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')

    def test_token_auth(self):
        res = self.client.post('/api-token-auth/', {'username': 'me', 'password': 'pw-me-12345'})
        self.assertEqual(200, res.status_code)
        self.assertIn('token', res.json())

    def test_api_paths(self):
        token = Token.objects.create(user=self.me)
        auth = {'HTTP_AUTHORIZATION': f'Token {token.key}'}
        for path in ('/api_root/Post/', '/api/sessions/', '/api/events/', '/api/notes/', '/api/stats/daily/',
                     '/api/stats/monthly/', '/api/control/', '/api/status/'):
            with self.subTest(path=path):
                self.assertEqual(200, self.client.get(path, **auth).status_code)
