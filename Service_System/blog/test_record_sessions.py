"""스터디 기록 ↔ 측정 구간 연결: 묶음(10분 이하 간격) · 저장/수정 · 타인 세션 거부 · 세션 없는 날 · API 호환."""
import shutil
import tempfile
import uuid
from datetime import datetime, timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from blog import records
from blog.models import Post
from study.models import StudySession

GIF = (b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,'
       b'\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;')
MEDIA = tempfile.mkdtemp(prefix='focus-test-media-')


def at(day, h, m=0):
    return timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=h, minutes=m))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], MEDIA_ROOT=MEDIA)
class RecordSessionsBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.me = User.objects.create_user('me', password='pw-me-12345')
        self.other = User.objects.create_user('other', password='pw-other-12345')
        self.day = timezone.localdate() - timedelta(days=1)
        # 16:02~16:40, 16:45~17:58 (간격 5분 → 한 묶음), 20:00~20:30 (간격 2시간 → 따로)
        self.a = self.session(self.me, at(self.day, 16, 2), 38 * 60, distracted=60)
        self.b = self.session(self.me, at(self.day, 16, 45), 73 * 60, distracted=180)
        self.c = self.session(self.me, at(self.day, 20, 0), 30 * 60)
        self.theirs = self.session(self.other, at(self.day, 10, 0), 3600)
        self.client.login(username='me', password='pw-me-12345')

    def session(self, user, start, present, distracted=0):
        return StudySession.objects.create(user=user, started_at=start, ended_at=start + timedelta(seconds=present),
                                           present_sec=present, distracted_sec=distracted, client_uuid=uuid.uuid4())

    def photo(self):
        return SimpleUploadedFile('p.gif', GIF, content_type='image/gif')

    def new(self, sessions=(), day=None, **extra):
        data = {'study_date': (day or self.day).isoformat(), 'title': '기록', 'text': '내용',
                'image': self.photo(), 'sessions': list(sessions), **extra}
        return self.client.post('/post/new/', data)


class GroupingTest(RecordSessionsBase):
    def test_groups_by_gap_and_label(self):
        groups = records.group_sessions(records.day_sessions(self.me, self.day))
        self.assertEqual([[self.a.pk, self.b.pk], [self.c.pk]], [g['ids'] for g in groups])
        g = groups[0]
        self.assertEqual(('16:02', '17:58', 2), (g['start'], g['end'], g['count']))
        # 순공 = (38분-1분) + (73분-3분) = 107분 = 1시간 47분, 딴짓 4분
        self.assertEqual('16:02 ~ 17:58 · 순공 1시간 47분 · 딴짓 4분', g['label'])
        self.assertEqual('20:00 ~ 20:30 · 순공 30분', groups[1]['label'])     # 딴짓 없으면 생략
        self.assertEqual(f'{self.a.pk},{self.b.pk}', g['key'])

    def test_gap_boundary(self):
        d = self.day - timedelta(days=1)
        s1 = self.session(self.me, at(d, 9, 0), 600)
        s2 = self.session(self.me, at(d, 9, 20), 600)     # 정확히 10분 간격 → 묶음
        s3 = self.session(self.me, at(d, 9, 41), 600)     # 11분 간격 → 따로
        self.assertEqual([[s1.pk, s2.pk], [s3.pk]], [g['ids'] for g in records.group_sessions([s3, s1, s2])])


class SaveAndEditTest(RecordSessionsBase):
    def test_new_with_group_saves_sessions(self):
        res = self.new([f'{self.a.pk},{self.b.pk}'])
        post = Post.objects.get()
        self.assertRedirects(res, f'/post/{post.pk}/')
        self.assertEqual({self.a.pk, self.b.pk}, set(post.sessions.values_list('pk', flat=True)))
        self.assertEqual(self.day, post.study_date)
        html = self.client.get(f'/post/{post.pk}/').content.decode()
        self.assertIn('연결된 측정', html)
        self.assertIn('16:02 ~ 17:58 · 순공 1시간 47분 · 딴짓 4분', html)
        self.assertIn('순공 합계 1시간 47분', html)

    def test_multiple_groups_and_edit(self):
        self.new([f'{self.a.pk},{self.b.pk}', str(self.c.pk)])
        post = Post.objects.get()
        self.assertEqual(3, post.sessions.count())
        html = self.client.get(f'/post/{post.pk}/').content.decode()
        self.assertIn('순공 합계 2시간 17분', html)
        # 수정: 앞 묶음 빼고 뒤 묶음만
        res = self.client.post(f'/post/{post.pk}/edit/', {'study_date': self.day.isoformat(), 'title': '고침',
                                                          'text': '내용', 'sessions': [str(self.c.pk)]})
        self.assertRedirects(res, f'/post/{post.pk}/')
        self.assertEqual([self.c.pk], list(post.sessions.values_list('pk', flat=True)))
        # 수정: 연결 모두 해제
        self.client.post(f'/post/{post.pk}/edit/', {'study_date': self.day.isoformat(), 'title': '고침', 'text': '내용'})
        self.assertEqual(0, post.sessions.count())

    def test_edit_form_preselects_linked_groups(self):
        self.new([str(self.c.pk)])
        post = Post.objects.get()
        html = self.client.get(f'/post/{post.pk}/edit/').content.decode()
        self.assertIn(f'value="{self.c.pk}" data-focus="1800.0" checked', html)
        self.assertNotIn(f'value="{self.a.pk},{self.b.pk}" data-focus="6420.0" checked', html)
        self.assertIn('순공 합계 <b id="segs-sum">30분</b>', html)

    def test_others_session_rejected(self):
        res = self.new([str(self.theirs.pk)])
        self.assertContains(res, '본인의 측정 구간만 연결할 수 있어요')
        self.assertFalse(Post.objects.exists())
        res = self.new([f'{self.a.pk},{self.theirs.pk}'])      # 묶음에 몰래 섞어도 거부
        self.assertContains(res, '본인의 측정 구간만')
        res = self.new(['999999'])
        self.assertContains(res, '본인의 측정 구간만')
        res = self.new(['abc'])
        self.assertEqual(200, res.status_code)
        self.assertFalse(Post.objects.exists())

    def test_session_of_other_date_rejected(self):
        res = self.new([str(self.c.pk)], day=self.day - timedelta(days=3))
        self.assertContains(res, '고른 날짜의 측정 구간만')
        self.assertFalse(Post.objects.exists())

    def test_day_without_sessions(self):
        empty_day = self.day - timedelta(days=5)
        html = self.client.get('/post/new/').content.decode()
        self.assertIn(f'value="{timezone.localdate().isoformat()}"', html)   # 날짜 기본값 오늘
        res = self.client.get('/records/sessions/', {'date': empty_day.isoformat()})
        self.assertEqual([], res.json()['groups'])
        res = self.new([], day=empty_day)
        post = Post.objects.get()
        self.assertRedirects(res, f'/post/{post.pk}/')
        self.assertEqual(0, post.sessions.count())
        self.assertNotIn('연결된 측정', self.client.get(f'/post/{post.pk}/').content.decode())
        # 세션 없는 날을 고른 채 다시 그리면 안내 문구가 보인다
        res = self.client.post('/post/new/', {'study_date': empty_day.isoformat(), 'title': '', 'text': ''})
        self.assertContains(res, '이 날은 측정 기록이 없어요')


class SessionsEndpointTest(RecordSessionsBase):
    def test_own_groups_only(self):
        body = self.client.get('/records/sessions/', {'date': self.day.isoformat()}).json()
        self.assertEqual(2, len(body['groups']))
        self.assertEqual({'key', 'label', 'focus_sec', 'count'}, set(body['groups'][0]))
        self.assertNotIn(str(self.theirs.pk), ','.join(g['key'] for g in body['groups']))

    def test_bad_date_and_login(self):
        self.assertEqual(400, self.client.get('/records/sessions/', {'date': 'nope'}).status_code)
        self.client.logout()
        res = self.client.get('/records/sessions/', {'date': self.day.isoformat()})
        self.assertEqual(302, res.status_code)


class ApiCompatTest(RecordSessionsBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.me).key}')

    def test_old_style_post_still_works(self):
        """Edge _post_blog · 앱 업로드와 같은 형식 (세션 · 날짜 없음)."""
        now = timezone.now().isoformat()
        res = self.api.post('/api_root/Post/', {'title': '캡처', 'text': 'x', 'created_date': now,
                                                'published_date': now, 'image': self.photo()}, format='multipart')
        self.assertEqual(201, res.status_code)
        self.assertEqual([], res.data['sessions'])
        self.assertIsNone(res.data['study_date'])
        res = self.api.post('/api_root/Post/', {'title': '사진 없음', 'text': 'y'})   # 예전처럼 사진 없이도
        self.assertEqual(201, res.status_code)

    def test_response_has_linked_summary_read_only(self):
        self.new([f'{self.a.pk},{self.b.pk}'])
        post = Post.objects.get()
        item = self.api.get(f'/api_root/Post/{post.pk}/').json()
        self.assertEqual({self.a.pk, self.b.pk}, {s['id'] for s in item['sessions']})
        self.assertEqual({'id', 'started_at', 'ended_at', 'focus_sec'}, set(item['sessions'][0]))
        self.assertAlmostEqual(6420.0, item['sessions_focus_sec'])
        for key in ('id', 'author', 'author_name', 'title', 'text', 'created_date', 'published_date', 'image'):
            self.assertIn(key, item)                                                  # 예전 필드 그대로
        # 읽기 전용: API 로 세션을 보내도 바뀌지 않음
        self.api.patch(f'/api_root/Post/{post.pk}/', {'sessions': [self.c.pk], 'title': 't'}, format='json')
        self.assertEqual({self.a.pk, self.b.pk}, set(post.sessions.values_list('pk', flat=True)))


class ListLayoutTest(RecordSessionsBase):
    """목록: 날짜별 묶음(최신 날짜 위) · 측정 시간 → 제목 → 내용 · 사진은 있을 때만 작은 썸네일."""

    def make(self, title, day, sessions=(), photo=False):
        post = Post.objects.create(author=self.me, title=title, text=f'{title} 내용', study_date=day,
                                   published_date=timezone.now() - timedelta(minutes=5),
                                   image=self.photo() if photo else 'images/default_error.png')
        post.sessions.set(sessions)
        return post

    def test_meta_line_title_then_text(self):
        self.make('묶음 기록', self.day, [self.a, self.b], photo=True)
        html = self.client.get('/records/').content.decode()
        when = f'{self.day.month}월 {self.day.day}일 · 16:02~17:58 · <b>순공 1시간 47분</b>'
        self.assertIn(when, html)
        self.assertLess(html.index(when), html.index('<h3>묶음 기록</h3>'))
        self.assertLess(html.index('<h3>묶음 기록</h3>'), html.index('묶음 기록 내용'))
        self.assertIn('class="thumb"', html)                 # 사진 있으면 오른쪽 작은 썸네일

    def test_grouped_by_date_newest_first(self):
        older = self.day - timedelta(days=2)
        self.make('옛날', older)
        self.make('최근 A', self.day, [self.c])
        self.make('최근 B', self.day)
        html = self.client.get('/records/').content.decode()
        heads = [h for h in html.split('<h3 class="day-head">')[1:]]
        self.assertEqual(2, len(heads))
        self.assertTrue(heads[0].startswith(f'{self.day.month}월 {self.day.day}일'))
        self.assertTrue(heads[1].startswith(f'{older.month}월 {older.day}일'))
        self.assertLess(html.index('최근 A'), html.index('옛날'))
        self.assertIn('20:00~20:30', html)

    def test_study_date_beats_published_date(self):
        """공부한 날짜를 지난날로 고르면, 오늘 썼어도 그날 묶음에 들어간다."""
        old = self.make('지난날 기록', self.day - timedelta(days=4))
        self.make('오늘 기록', timezone.localdate())
        html = self.client.get('/records/').content.decode()
        self.assertLess(html.index('오늘 기록'), html.index('지난날 기록'))
        self.assertEqual(self.day - timedelta(days=4), Post.objects.get(pk=old.pk).study_date)

    def test_api_posts_without_study_date_use_published_date(self):
        Post.objects.create(author=self.me, title='Edge 게시', text='x', published_date=timezone.now() - timedelta(minutes=1))
        html = self.client.get('/records/').content.decode()
        today = timezone.localdate()
        self.assertIn(f'<div class="when">{today.month}월 {today.day}일</div>', html)


class EditWithoutPhotoTest(RecordSessionsBase):
    def test_default_image_hidden_and_edit_keeps_working(self):
        post = Post.objects.create(author=self.me, title='사진 없는 글', text='x', published_date=timezone.now())
        html = self.client.get(f'/post/{post.pk}/edit/').content.decode()
        self.assertNotIn('default_error.png', html)
        res = self.client.post(f'/post/{post.pk}/edit/', {'study_date': self.day.isoformat(), 'title': '고침', 'text': 'y',
                                                          'sessions': [str(self.c.pk)]})
        self.assertRedirects(res, f'/post/{post.pk}/')
        post.refresh_from_db()
        self.assertEqual('images/default_error.png', post.image.name)       # 기본값 그대로
        self.assertEqual([self.c.pk], list(post.sessions.values_list('pk', flat=True)))
