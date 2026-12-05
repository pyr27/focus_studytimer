"""앱 스터디 기록 작성 · 수정 API: /api_root/Post/ 의 session_ids · study_date · remove_image, GET /api/records/sessions/.

- 본인 세션만 연결 (타인 · 없는 세션 거부), 고른 날짜의 세션만
- 예전 요청 형식(Edge 게시 · 예전 앱 multipart, 세션 · 날짜 없음)은 그대로
- PATCH: session_ids 를 보내지 않으면 연결 유지, 빈 값이면 해제
"""
from datetime import timedelta
from unittest import mock

from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from blog.models import Post

from .test_record_sessions import RecordSessionsBase


class RecordApiBase(RecordSessionsBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.login(self.me)

    def login(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def linked(self, post_id):
        return set(Post.objects.get(pk=post_id).sessions.values_list('pk', flat=True))


class CreateWithSessionsTest(RecordApiBase):
    def test_multipart_saves_linked_sessions_and_date(self):
        res = self.api.post('/api_root/Post/', {
            'title': '12월 5일 공부 기록', 'text': '내용', 'study_date': self.day.isoformat(),
            'session_ids': [str(self.a.pk), str(self.b.pk)], 'image': self.photo()}, format='multipart')
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual({self.a.pk, self.b.pk}, self.linked(res.data['id']))
        self.assertEqual(self.day.isoformat(), res.data['study_date'])
        self.assertEqual(1, len(res.data['session_groups']))                       # 5분 간격 → 한 묶음
        g = res.data['session_groups'][0]
        self.assertEqual(sorted([self.a.pk, self.b.pk]), sorted(g['ids']))
        self.assertTrue(g['label'].startswith('16:02 ~ 17:58 · 순공 '))
        self.assertNotIn('session_ids', res.data)                                  # 쓰기 전용

    def test_comma_value_and_json_list(self):
        res = self.api.post('/api_root/Post/', {'title': 't', 'text': 'x', 'study_date': self.day.isoformat(),
                                                'session_ids': f'{self.a.pk},{self.b.pk}'}, format='multipart')
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual({self.a.pk, self.b.pk}, self.linked(res.data['id']))
        res = self.api.post('/api_root/Post/', {'title': 't', 'text': 'x', 'study_date': self.day.isoformat(),
                                                'session_ids': [self.c.pk]}, format='json')
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual({self.c.pk}, self.linked(res.data['id']))

    def test_others_session_rejected(self):
        theirs = self.session(self.other, self.a.started_at, 600)
        for ids in ([theirs.pk], [self.a.pk, theirs.pk], [999999]):
            res = self.api.post('/api_root/Post/', {'title': 't', 'text': 'x', 'study_date': self.day.isoformat(),
                                                    'session_ids': ids}, format='json')
            self.assertEqual(400, res.status_code, ids)
            self.assertEqual(['본인의 측정 구간만 연결할 수 있어요.'], res.data['session_ids'])
        self.assertFalse(Post.objects.exists())

    def test_session_of_other_day_rejected(self):
        res = self.api.post('/api_root/Post/', {'title': 't', 'text': 'x',
                                                'study_date': (self.day - timedelta(days=1)).isoformat(),
                                                'session_ids': [self.a.pk]}, format='json')
        self.assertEqual(400, res.status_code)
        self.assertEqual(['고른 날짜의 측정 구간만 연결할 수 있어요.'], res.data['session_ids'])

    def test_bad_ids_and_blank_title(self):
        res = self.api.post('/api_root/Post/', {'title': 't', 'text': 'x', 'session_ids': 'a,b'}, format='multipart')
        self.assertEqual(400, res.status_code)
        self.assertEqual(['측정 구간 값이 올바르지 않아요.'], res.data['session_ids'])
        res = self.api.post('/api_root/Post/', {'title': '   ', 'text': 'x'}, format='multipart')
        self.assertEqual(400, res.status_code)
        self.assertEqual(['제목을 입력해 주세요.'], res.data['title'])

    def test_no_sessions_day_and_date_only(self):
        """측정 기록이 없는 날도 쓸 수 있다 — 날짜만 남는다."""
        day = self.day - timedelta(days=3)
        res = self.api.post('/api_root/Post/', {'title': 't', 'text': '', 'study_date': day.isoformat()},
                            format='multipart')
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(day.isoformat(), res.data['study_date'])
        self.assertEqual([], res.data['sessions'])
        self.assertEqual([], res.data['session_groups'])

    def test_old_format_unchanged(self):
        """Edge _post_blog · 예전 앱: title · text · created_date · published_date · image, 세션 · 날짜 없음."""
        now = timezone.now().isoformat()
        res = self.api.post('/api_root/Post/', {'title': '캡처', 'text': 'x', 'created_date': now,
                                                'published_date': now, 'image': self.photo()}, format='multipart')
        self.assertEqual(201, res.status_code, res.data)
        self.assertIsNone(res.data['study_date'])
        self.assertEqual([], res.data['sessions'])
        post = Post.objects.get(pk=res.data['id'])
        res = self.api.patch(f'/api_root/Post/{post.pk}/', {'title': '수정', 'text': 'y'}, format='multipart')
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual('수정', res.data['title'])
        self.assertIsNone(res.data['study_date'])
        self.assertNotEqual('images/default_error.png', Post.objects.get(pk=post.pk).image.name)  # 사진 그대로


class UpdateSessionsTest(RecordApiBase):
    def make(self):
        res = self.api.post('/api_root/Post/', {'title': 't', 'text': 'x', 'study_date': self.day.isoformat(),
                                                'session_ids': [self.a.pk, self.b.pk], 'image': self.photo()},
                            format='multipart')
        self.assertEqual(201, res.status_code, res.data)
        return res.data['id']

    def test_patch_without_ids_keeps_links(self):
        pk = self.make()
        res = self.api.patch(f'/api_root/Post/{pk}/', {'title': '새 제목'}, format='multipart')
        self.assertEqual(200, res.status_code)
        self.assertEqual({self.a.pk, self.b.pk}, self.linked(pk))

    def test_patch_replace_and_clear(self):
        pk = self.make()
        res = self.api.patch(f'/api_root/Post/{pk}/', {'session_ids': [str(self.c.pk)]}, format='multipart')
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual({self.c.pk}, self.linked(pk))           # 날짜는 글의 study_date 로 검사
        res = self.api.patch(f'/api_root/Post/{pk}/', {'session_ids': ''}, format='multipart')
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual(set(), self.linked(pk))

    def test_patch_others_session_rejected_and_links_kept(self):
        pk = self.make()
        theirs = self.session(self.other, self.a.started_at, 600)
        res = self.api.patch(f'/api_root/Post/{pk}/', {'session_ids': [theirs.pk]}, format='json')
        self.assertEqual(400, res.status_code)
        self.assertEqual({self.a.pk, self.b.pk}, self.linked(pk))

    def test_change_date_with_sessions_of_new_day(self):
        pk = self.make()
        other_day = self.day - timedelta(days=1)
        d = self.session(self.me, self.a.started_at - timedelta(days=1), 900)
        res = self.api.patch(f'/api_root/Post/{pk}/', {'study_date': other_day.isoformat(),
                                                       'session_ids': [d.pk]}, format='json')
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual({d.pk}, self.linked(pk))
        self.assertEqual(other_day.isoformat(), res.data['study_date'])

    def test_remove_image(self):
        pk = self.make()
        res = self.api.patch(f'/api_root/Post/{pk}/', {'remove_image': 'true'}, format='multipart')
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual('images/default_error.png', Post.objects.get(pk=pk).image.name)
        self.assertEqual({self.a.pk, self.b.pk}, self.linked(pk))

    def test_others_post_404(self):
        pk = self.make()
        self.login(self.other)
        self.assertEqual(404, self.api.patch(f'/api_root/Post/{pk}/', {'title': 'x'}, format='json').status_code)
        self.assertEqual(404, self.api.delete(f'/api_root/Post/{pk}/').status_code)


class DaySessionsApiTest(RecordApiBase):
    def test_own_groups_only(self):
        self.session(self.other, self.a.started_at, 600)
        res = self.api.get('/api/records/sessions/', {'date': self.day.isoformat()})
        self.assertEqual(200, res.status_code)
        self.assertEqual(self.day.isoformat(), res.data['date'])
        groups = res.data['groups']
        self.assertEqual(2, len(groups))                                           # 16:02~17:58 · 20:00~20:30
        self.assertEqual(sorted([self.a.pk, self.b.pk]), sorted(groups[0]['ids']))
        self.assertEqual([self.c.pk], groups[1]['ids'])
        self.assertEqual({'ids', 'start', 'end', 'focus_sec', 'distracted_sec', 'count', 'label'}, set(groups[0]))
        self.assertEqual(('16:02', '17:58', 2), (groups[0]['start'], groups[0]['end'], groups[0]['count']))
        self.assertIn('딴짓 4분', groups[0]['label'])
        self.login(self.other)
        theirs = self.api.get('/api/records/sessions/', {'date': self.day.isoformat()}).data['groups']
        self.assertEqual(2, len(theirs))                                           # 10:00 · 16:02 (타인 것만)

    def test_requires_token_and_valid_date(self):
        self.assertEqual(400, self.api.get('/api/records/sessions/', {'date': '2026-13-01'}).status_code)
        self.assertEqual([], self.api.get('/api/records/sessions/', {'date': '2001-01-01'}).data['groups'])
        with mock.patch('django.utils.timezone.localdate', return_value=self.day):
            self.assertEqual(self.day.isoformat(), self.api.get('/api/records/sessions/').data['date'])
        self.api.credentials()
        self.assertEqual(401, self.api.get('/api/records/sessions/', {'date': self.day.isoformat()}).status_code)
        self.client.force_login(self.me)                                            # 웹 세션 로그인으로는 안 됨
        self.assertEqual(401, self.client.get('/api/records/sessions/', {'date': self.day.isoformat()}).status_code)
