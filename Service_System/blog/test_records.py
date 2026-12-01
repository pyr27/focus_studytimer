"""스터디 기록 (예전 블로그) 화면 테스트 — Post 모델 · /api_root/Post/ 는 그대로, 이름 · 주소 · 화면만 바뀜.

- /records/ 카드 목록: 사진 썸네일 · 제목 · 내용 일부 · 작성일 · 작성자 · 그날 작성자 순공 (study.stats 일 집계)
- 빈 상태 안내, 작성 화면 제목 기본값 · 사진 미리보기, 모든 화면 인디고 톤 · '블로그' 문구 없음
- API 응답 형식 유지
"""
import uuid
from datetime import datetime, timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token

from blog.models import Post
from blog.views import default_title
from study.models import StudySession
from study.stats import daily_focus_map, daily_summary


def at(day, hour):
    return timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=hour))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RecordsTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.other = User.objects.create_user('other', password='pw-other-12345')
        cls.today = timezone.localdate()
        cls.yesterday = cls.today - timedelta(days=1)

    def setUp(self):
        self.client.login(username='me', password='pw-me-12345')

    def session(self, user, start, focus, distracted=0):
        return StudySession.objects.create(user=user, started_at=start, ended_at=start + timedelta(seconds=focus + distracted),
                                           present_sec=focus + distracted, distracted_sec=distracted,
                                           client_uuid=uuid.uuid4())

    def post(self, author, title, day, text='오늘 DP 점화식 복습'):
        # 오늘 글은 지금보다 조금 전 (목록은 게시일이 지난 글만 보여 줌), 지난 날은 그날 밤
        when = timezone.now() - timedelta(minutes=1) if day == self.today else at(day, 21)
        return Post.objects.create(author=author, title=title, text=text, published_date=when)


class DayFocusTest(RecordsTestBase):
    def test_card_shows_author_focus_of_that_day(self):
        self.session(self.me, at(self.yesterday, 10), focus=3900, distracted=300)   # 1시간 5분
        self.session(self.me, at(self.today, 9), focus=600)                        # 다른 날
        self.session(self.other, at(self.yesterday, 10), focus=7200)               # 다른 사용자
        self.post(self.me, '어제 기록', self.yesterday)
        html = self.client.get('/records/').content.decode()
        self.assertIn('어제 기록', html)
        self.assertIn('그날 순공 1시간 5분', html)
        self.assertNotIn('그날 순공 2시간', html)

    def test_no_session_that_day(self):
        self.post(self.me, '측정 없는 날', self.yesterday)
        self.assertContains(self.client.get('/records/'), '그날 측정 없음')

    def test_map_matches_daily_summary(self):
        self.session(self.me, at(self.yesterday, 10), focus=1000, distracted=50)
        self.session(self.me, at(self.yesterday, 15), focus=500)
        self.session(self.other, at(self.today, 8), focus=42)
        pairs = [(self.me.pk, self.yesterday), (self.other.pk, self.today), (self.me.pk, self.today)]
        got = daily_focus_map(pairs)
        for uid, day in pairs:
            user = User.objects.get(pk=uid)
            self.assertAlmostEqual(daily_summary(user, day)['focus_sec'], got[(uid, day)])
        self.assertEqual({}, daily_focus_map([]))

    def test_list_query_count_does_not_grow_per_card(self):
        for i in range(6):
            self.post(self.me, f'기록 {i}', self.today - timedelta(days=i))
        with self.assertNumQueries(5):  # 세션 · 사용자 · 글 수 · 글(+작성자) · 순공 집계 각 1번
            self.client.get('/records/')

    def test_pagination_keeps_search(self):
        for i in range(14):
            self.post(self.me, f'페이지 {i:02d}', self.today - timedelta(days=i), text='찾을말')
        first = self.client.get('/records/', {'q': '찾을말'}).content.decode()
        self.assertIn('검색 결과 14건', first)
        self.assertIn('?q=%EC%B0%BE%EC%9D%84%EB%A7%90&amp;page=2', first)
        self.assertEqual(12, first.count('class="rec"'))
        second = self.client.get('/records/', {'q': '찾을말', 'page': 2}).content.decode()
        self.assertEqual(2, second.count('class="rec"'))
        self.assertIn('2 / 2', second)


class RecordsPagesTest(RecordsTestBase):
    def test_empty_state(self):
        self.post(self.other, '남의 글은 안 보임', self.today)
        res = self.client.get('/records/')
        self.assertContains(res, '첫 스터디 기록을 남겨 보세요')
        self.assertContains(res, 'href="/post/new/"')
        self.assertNotContains(res, '남의 글은 안 보임')
        self.client.logout()
        self.assertRedirects(self.client.get('/records/'), '/accounts/login/?next=/records/')

    def test_card_parts(self):
        self.post(self.me, '알고리즘 정리', self.today, text='가' * 200)
        res = self.client.get('/records/')
        self.assertContains(res, 'class="rec"')
        self.assertContains(res, '사진 없음')               # 기본 이미지 → 자리표시
        self.assertContains(res, '가' * 89 + '…')          # 내용 일부
        self.assertContains(res, f'{self.today.month}월 {self.today.day}일 · me')

    def test_search_still_works(self):
        self.post(self.me, '파이썬', self.today, text='리스트')
        self.post(self.me, '자바', self.today, text='배열')
        res = self.client.get('/records/', {'q': '리스트'})
        self.assertContains(res, '파이썬')
        self.assertNotContains(res, '자바')
        self.assertContains(self.client.get('/records/', {'q': '없는말'}), '검색 결과가 없어요')

    def test_new_form_default_title_and_preview(self):
        self.client.login(username='me', password='pw-me-12345')
        res = self.client.get('/post/new/')
        self.assertContains(res, f'value="{self.today.month}월 {self.today.day}일 공부 기록"')
        self.assertContains(res, 'id="photo-preview"')
        self.assertContains(res, 'accept="image/*"')
        self.assertEqual('12월 1일 공부 기록', default_title(datetime(2026, 12, 1).date()))

    def test_edit_keeps_title_and_shows_labels(self):
        post = self.post(self.me, '원래 제목', self.today)
        self.client.login(username='me', password='pw-me-12345')
        res = self.client.get(f'/post/{post.pk}/edit/')
        self.assertContains(res, 'value="원래 제목"')
        self.assertContains(res, '기록 수정')
        for label in ('제목', '내용', '사진'):
            self.assertContains(res, label)

    def test_detail_shows_day_focus(self):
        self.session(self.me, at(self.today, 9), focus=1500)
        post = self.post(self.me, '상세', self.today)
        res = self.client.get(f'/post/{post.pk}/')
        self.assertContains(res, '그날 순공 25분')
        self.assertContains(res, '스터디 기록 목록')


class UnifiedStyleTest(RecordsTestBase):
    def pages(self):
        post = self.post(self.me, '스타일', self.today)
        anon = ['/', '/accounts/login/', '/signup/']
        auth = ['/records/', f'/post/{post.pk}/', '/post/new/', f'/post/{post.pk}/edit/', f'/post/{post.pk}/delete/',
                '/dashboard/']
        return anon, auth

    def test_all_pages_indigo_without_old_blog(self):
        anon, auth = self.pages()
        self.client.logout()
        for url in anon:
            self.check(url)
        self.client.login(username='me', password='pw-me-12345')
        for url in auth:
            self.check(url)

    def check(self, url):
        with self.subTest(url=url):
            res = self.client.get(url)
            self.assertEqual(200, res.status_code)
            html = res.content.decode()
            self.assertIn('#5B5BD6', html)                     # 대시보드 인디고
            self.assertNotIn('bootstrap', html.lower())        # 예전 주황 Bootstrap 테마 없음
            self.assertNotIn('blog.css', html)
            self.assertNotIn('블로그', html)
            self.assertNotIn('web-blog', html)

    def test_menu_between_dashboard_and_records(self):
        self.client.login(username='me', password='pw-me-12345')
        dash = self.client.get('/dashboard/').content.decode()
        self.assertIn('href="/dashboard/" aria-current="page">대시보드', dash)
        self.assertIn('href="/records/">스터디 기록', dash)
        records = self.client.get('/records/').content.decode()
        self.assertIn('href="/dashboard/">대시보드', records)
        self.assertIn('class="tab on" href="/records/" aria-current="page">스터디 기록', records)


class ApiUnchangedTest(RecordsTestBase):
    def test_post_api_fields(self):
        self.post(self.me, 'API', self.today)
        token = Token.objects.create(user=self.me)
        res = self.client.get('/api_root/Post/', HTTP_AUTHORIZATION=f'Token {token.key}')
        self.assertEqual(200, res.status_code)
        self.assertEqual({'id', 'author', 'author_name', 'title', 'text', 'created_date', 'published_date', 'image'},
                         set(res.json()[0]))


class WordingTest(RecordsTestBase):
    """문구만 변경 (동작 그대로): 작성 · 수정 입력 이름, 대시보드 안내, API 화면 제목."""

    def test_form_labels_korean(self):
        post = self.post(self.me, '수정할 글', self.today)
        post.image = 'images/2026/12/01/x.jpg'
        post.save()
        self.client.login(username='me', password='pw-me-12345')
        for url in ('/post/new/', f'/post/{post.pk}/edit/'):
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                for label in ('>제목</label>', '>내용</label>', '>사진</label>'):
                    self.assertIn(label, html)
                for english in ('>Title', '>Text', '>Image', 'Currently:', 'Change:'):
                    self.assertNotIn(english, html)
        html = self.client.get(f'/post/{post.pk}/edit/').content.decode()
        self.assertIn('지금 사진', html)
        self.assertIn('바꾸기', html)

    def test_dashboard_mentions_start_focus_bat(self):
        self.client.login(username='me', password='pw-me-12345')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('Edge(start_focus.bat)를 실행', html)
        self.assertNotIn('detect.py', html)

    def test_api_page_title_study_record(self):
        self.post(self.me, 'API 화면', self.today)
        pk = Post.objects.get(title='API 화면').pk
        token = Token.objects.create(user=self.me)
        auth = {'HTTP_AUTHORIZATION': f'Token {token.key}', 'HTTP_ACCEPT': 'text/html'}
        self.assertContains(self.client.get('/api_root/Post/', **auth), '<h1>Study Record List</h1>', html=False)
        self.assertContains(self.client.get(f'/api_root/Post/{pk}/', **auth), '<h1>Study Record Instance</h1>', html=False)
        self.assertNotContains(self.client.get('/api_root/Post/', **auth), 'Intruder Image')
        res = self.client.get('/api_root/Post/', HTTP_AUTHORIZATION=f'Token {token.key}')  # JSON 응답은 그대로
        self.assertEqual('application/json', res['Content-Type'])
        self.assertEqual('API 화면', res.json()[0]['title'])
