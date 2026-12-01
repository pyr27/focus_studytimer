from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Post


class PostAPITestCase(APITestCase):
    """/api_root/Post/ — Token 필수, 본인 글만 (Edge UPLOAD_POSTS · 앱 기록 탭이 쓰는 방식)."""

    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass123")
        self.other = User.objects.create_user(username="otheruser", password="testpass123")
        self.post = Post.objects.create(author=self.user, title="테스트 게시글", text="자동 테스트로 생성된 게시글입니다.",
                                        created_date=timezone.now(), published_date=timezone.now())
        self.others_post = Post.objects.create(author=self.other, title="남의 글", text="비공개",
                                               published_date=timezone.now())
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def test_get_post_list_only_mine(self):
        response = self.client.get('/api_root/Post/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        titles = [item['title'] for item in response.data]
        self.assertEqual(["테스트 게시글"], titles)

    def test_create_post_as_token_user(self):
        """Edge _post_blog 와 같은 형식 (author 없음) → 작성자 = Token 사용자"""
        now = timezone.now().isoformat()
        response = self.client.post('/api_root/Post/', {'title': '새 글', 'text': 'POST 테스트',
                                                        'created_date': now, 'published_date': now})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.user.pk, response.data['author'])
        self.assertEqual('testuser', response.data['author_name'])

    def test_author_in_body_is_ignored(self):
        response = self.client.post('/api_root/Post/', {'title': '사칭', 'text': 'x', 'author': self.other.pk})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.user, Post.objects.get(title='사칭').author)

    def test_others_post_is_404(self):
        url = f'/api_root/Post/{self.others_post.pk}/'
        self.assertEqual(404, self.client.get(url).status_code)
        self.assertEqual(404, self.client.patch(url, {'title': '수정'}).status_code)
        self.assertEqual(404, self.client.delete(url).status_code)
        self.others_post.refresh_from_db()
        self.assertEqual('남의 글', self.others_post.title)

    def test_own_post_update_and_delete(self):
        url = f'/api_root/Post/{self.post.pk}/'
        self.assertEqual(200, self.client.patch(url, {'title': '고침'}).status_code)
        self.assertEqual(204, self.client.delete(url).status_code)

    def test_token_required(self):
        self.client.credentials()
        self.assertEqual(401, self.client.get('/api_root/Post/').status_code)
        self.assertEqual(401, self.client.post('/api_root/Post/', {'title': 'x', 'text': 'x',
                                                                   'author': self.user.pk}).status_code)
        self.assertEqual(401, self.client.delete(f'/api_root/Post/{self.post.pk}/').status_code)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())
        # 웹 로그인(세션)만으로는 안 된다 — Token 필수
        self.client.login(username='testuser', password='testpass123')
        self.assertEqual(401, self.client.get('/api_root/Post/').status_code)

    def test_api_root_allowed_methods(self):
        response = self.client.options('/api_root/Post/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('GET', response['Allow'])
        self.assertIn('POST', response['Allow'])


class BlogWebTestCase(TestCase):
    """웹 스터디 기록 — 로그인 필수, 본인 글만 (다른 사람 글은 관리자라도 404)."""

    def setUp(self):
        self.owner = User.objects.create_user(username="owner", password="pw12345!")
        self.other = User.objects.create_user(username="other", password="pw12345!")
        self.admin = User.objects.create_user(username="boss", password="pw12345!", is_staff=True)
        now = timezone.now()
        self.old = Post.objects.create(author=self.owner, title="옛날 글", text="사과",
                                       published_date=now - timezone.timedelta(days=1))
        self.new = Post.objects.create(author=self.owner, title="최신 글", text="바나나",
                                       published_date=now)
        self.others = Post.objects.create(author=self.other, title="남의 글", text="체리", published_date=now)

    def test_list_cards_newest_first_with_excerpt_only_mine(self):
        self.client.login(username="owner", password="pw12345!")
        html = self.client.get('/records/').content.decode()
        self.assertLess(html.index("최신 글"), html.index("옛날 글"))
        self.assertIn("사과", html)  # 스터디 기록 카드: 내용 일부
        self.assertNotIn("남의 글", html)

    def test_anonymous_redirected_to_login_everywhere(self):
        for url in ('/records/', f'/post/{self.old.pk}/', '/post/new/', f'/post/{self.old.pk}/edit/',
                    f'/post/{self.old.pk}/delete/', '/records/?q=사과'):
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertEqual(302, res.status_code)
                self.assertTrue(res['Location'].startswith('/accounts/login/?next='))

    def test_logged_in_shows_new_and_logout(self):
        self.client.login(username="owner", password="pw12345!")
        res = self.client.get('/records/')
        self.assertContains(res, '/post/new/')
        self.assertContains(res, 'action="/accounts/logout/"')

    def test_logout_via_post(self):
        self.client.login(username="owner", password="pw12345!")
        res = self.client.post('/accounts/logout/')
        self.assertEqual(res.status_code, 302)

    def test_login_page_renders(self):
        res = self.client.get('/accounts/login/')
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "로그인")

    def test_search_only_my_posts(self):
        self.client.login(username="owner", password="pw12345!")
        res = self.client.get('/records/', {'q': '바나나'})
        self.assertContains(res, "최신 글")
        self.assertNotContains(res, "옛날 글")
        res = self.client.get('/records/', {'q': '체리'})  # 남의 글 내용
        self.assertNotContains(res, "남의 글")
        self.assertContains(res, "검색 결과가 없어요")

    def test_detail_own_post_has_buttons(self):
        self.client.login(username="owner", password="pw12345!")
        res = self.client.get(f'/post/{self.old.pk}/')
        self.assertContains(res, f'/post/{self.old.pk}/edit/')
        self.assertContains(res, "링크 복사")

    def test_others_post_is_404_even_for_admin(self):
        for name in ("other", "boss"):
            self.client.login(username=name, password="pw12345!")
            for url in (f'/post/{self.old.pk}/', f'/post/{self.old.pk}/edit/', f'/post/{self.old.pk}/delete/'):
                with self.subTest(user=name, url=url):
                    self.assertEqual(404, self.client.get(url).status_code)
            self.assertEqual(404, self.client.post(f'/post/{self.old.pk}/delete/').status_code)
            self.assertEqual(404, self.client.post(f'/post/{self.old.pk}/edit/', {'title': 'x', 'text': 'y'}).status_code)
        self.assertTrue(Post.objects.filter(pk=self.old.pk, title="옛날 글").exists())

    def test_owner_edit_and_delete(self):
        self.client.login(username="owner", password="pw12345!")
        self.client.post(f'/post/{self.old.pk}/edit/', {'title': '수정됨', 'text': '본문'})
        self.old.refresh_from_db()
        self.assertEqual(self.old.title, '수정됨')
        self.assertEqual(self.old.author, self.owner)
        self.assertRedirects(self.client.post(f'/post/{self.old.pk}/delete/'), '/records/')
        self.assertFalse(Post.objects.filter(pk=self.old.pk).exists())

    def test_signup_creates_active_user_logged_in(self):
        res = self.client.post('/signup/', {
            'username': 'newbie', 'password1': 'Str0ng!pass', 'password2': 'Str0ng!pass',
            'phone': '010-1234-5678',
        }, follow=True)
        self.assertContains(res, "가입을 환영해요")
        self.assertNotContains(res, "승인")
        user = User.objects.get(username='newbie')
        self.assertTrue(user.is_active)
        self.assertEqual(user.profile.phone, '01012345678')  # 숫자만 저장
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
