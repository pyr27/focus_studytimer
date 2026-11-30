"""S5 공부 기록 API 테스트 (CRUD · Token 필수 · 본인 것만 · 사진 · 태그)."""
import io
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from . import serializers
from .models import StudyNote

MEDIA = tempfile.mkdtemp(prefix='focus-notes-test-')


def png(name='note.png', size=(8, 8)):
    buf = io.BytesIO()
    Image.new('RGB', size, (91, 91, 214)).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], MEDIA_ROOT=MEDIA)
class StudyNoteAPITest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('me', password='pw-me-12345')
        cls.other = User.objects.create_user('other', password='pw-other-12345')

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.auth(self.me)

    def auth(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def create(self, **kw):
        body = {'date': '2026-12-05', 'content': '알고리즘 DP 복습', 'tags': ['Text', 'Paper']}
        body.update(kw)
        return self.client.post('/api/notes/', body, format='json')

    # ------------------------------------------------------------------ 인증 · 소유
    def test_token_required(self):
        self.client.credentials()
        self.assertEqual(self.client.get('/api/notes/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.create().status_code, status.HTTP_401_UNAUTHORIZED)

    def test_session_login_is_not_enough(self):
        """Token 필수: 웹 세션 로그인만으로는 접근 불가."""
        self.client.credentials()
        self.client.force_login(self.me)
        self.assertEqual(self.client.get('/api/notes/').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_only_my_notes(self):
        theirs = StudyNote.objects.create(user=self.other, date='2026-12-05', content='비밀')
        self.create()
        res = self.client.get('/api/notes/')
        self.assertEqual([n['content'] for n in res.data], ['알고리즘 DP 복습'])
        for method in ('get', 'patch', 'put', 'delete'):
            r = getattr(self.client, method)(f'/api/notes/{theirs.id}/', {'content': 'x'}, format='json')
            self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND, method)
        theirs.refresh_from_db()
        self.assertEqual(theirs.content, '비밀')

    def test_user_in_body_is_ignored(self):
        res = self.create(user=self.other.id)
        self.assertEqual(StudyNote.objects.get(pk=res.data['id']).user, self.me)

    # ------------------------------------------------------------------ CRUD
    def test_crud(self):
        res = self.create()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        nid = res.data['id']
        self.assertEqual((res.data['date'], res.data['tags'], res.data['image']), ('2026-12-05', ['Text', 'Paper'], None))
        self.assertNotIn('remove_image', res.data)

        res = self.client.patch(f'/api/notes/{nid}/', {'content': '수정됨'}, format='json')
        self.assertEqual((res.status_code, res.data['content'], res.data['tags']), (200, '수정됨', ['Text', 'Paper']))

        res = self.client.get(f'/api/notes/{nid}/')
        self.assertEqual(res.data['content'], '수정됨')

        self.assertEqual(self.client.delete(f'/api/notes/{nid}/').status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(StudyNote.objects.exists())

    def test_filter_by_date_and_month(self):
        self.create(date='2026-12-05')
        self.create(date='2026-12-20', content='b')
        self.create(date='2027-01-02', content='c')
        self.assertEqual([n['date'] for n in self.client.get('/api/notes/', {'date': '2026-12-05'}).data], ['2026-12-05'])
        self.assertEqual(self.client.get('/api/notes/', {'date': '2026-12-06'}).data, [])
        self.assertEqual([n['date'] for n in self.client.get('/api/notes/', {'month': '2026-12'}).data],
                         ['2026-12-20', '2026-12-05'])
        self.assertEqual(self.client.get('/api/notes/', {'month': '12-2026'}).status_code, 400)
        self.assertEqual(self.client.get('/api/notes/', {'date': 'yesterday'}).status_code, 400)

    def test_one_note_per_date(self):
        self.create()
        res = self.create(content='두 번째')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('date', res.data)
        self.auth(self.other)  # 다른 사용자는 같은 날짜 가능
        self.assertEqual(self.create().status_code, status.HTTP_201_CREATED)

    def test_cannot_move_note_onto_existing_date(self):
        self.create(date='2026-12-05')
        nid = self.create(date='2026-12-06').data['id']
        res = self.client.patch(f'/api/notes/{nid}/', {'date': '2026-12-05'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        res = self.client.patch(f'/api/notes/{nid}/', {'date': '2026-12-06', 'content': '같은 날짜 유지'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    # ------------------------------------------------------------------ 태그
    def test_tags_are_cleaned(self):
        res = self.create(tags=[' Text ', 'Text', '', 'Paper'])
        self.assertEqual(res.data['tags'], ['Text', 'Paper'])

    def test_bad_tags_400(self):
        for bad in ('Text', [1, 2], ['x' * 41], [f't{i}' for i in range(11)]):
            res = self.create(tags=bad)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad)
            self.assertIn('tags', res.data)

    # ------------------------------------------------------------------ 사진 (multipart)
    def test_multipart_with_image_and_json_tags(self):
        res = self.client.post('/api/notes/', {'date': '2026-12-05', 'content': '필기', 'image': png(),
                                               'tags': json.dumps(['Handwriting', 'Paper'])}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data['tags'], ['Handwriting', 'Paper'])
        self.assertTrue(res.data['image'].startswith('http://testserver/media/notes/'))
        note = StudyNote.objects.get()
        self.assertNotIn('note', Path(note.image.name).name)  # 원래 파일 이름 대신 무작위 이름
        self.assertTrue(Path(note.image.path).exists())

    def test_replace_and_remove_image_deletes_old_file(self):
        nid = self.client.post('/api/notes/', {'date': '2026-12-05', 'image': png()}, format='multipart').data['id']
        first = Path(StudyNote.objects.get(pk=nid).image.path)
        self.client.patch(f'/api/notes/{nid}/', {'image': png('b.png')}, format='multipart')
        second = Path(StudyNote.objects.get(pk=nid).image.path)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        res = self.client.patch(f'/api/notes/{nid}/', {'remove_image': 'true'}, format='multipart')
        self.assertIsNone(res.data['image'])
        self.assertFalse(second.exists())

    def test_delete_removes_image_file(self):
        nid = self.client.post('/api/notes/', {'date': '2026-12-05', 'image': png()}, format='multipart').data['id']
        path = Path(StudyNote.objects.get(pk=nid).image.path)
        self.client.delete(f'/api/notes/{nid}/')
        self.assertFalse(path.exists())

    def test_non_image_rejected(self):
        fake = SimpleUploadedFile('x.png', b'not an image', content_type='image/png')
        res = self.client.post('/api/notes/', {'date': '2026-12-05', 'image': fake}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('image', res.data)

    def test_image_too_large_rejected(self):
        with mock.patch.object(serializers, 'MAX_IMAGE_BYTES', 10):  # 5MB 대신 10바이트로 낮춰 확인
            res = self.client.post('/api/notes/', {'date': '2026-12-05', 'image': png()}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('5MB', str(res.data['image']))
