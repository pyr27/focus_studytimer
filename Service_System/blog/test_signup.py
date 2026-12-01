"""2단계 회원가입: 승인 절차 제거 · 전화번호 필수 · 형식 검증 · 중복 방지 · 본인 외 비노출."""
from importlib import import_module

from django.apps import apps as global_apps
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.authtoken.models import Token

from blog.models import Post, Profile
from blog.phone import format_phone, mask_phone, normalize_phone

PW = 'Str0ng!pass'


def signup(client, username, phone):
    return client.post('/signup/', {'username': username, 'password1': PW, 'password2': PW, 'phone': phone})


class PhoneHelperTest(TestCase):
    def test_normalize(self):
        self.assertEqual('01012345678', normalize_phone('010-1234-5678'))
        self.assertEqual('01012345678', normalize_phone(' 010 1234 5678 '))
        self.assertEqual('0101234567', normalize_phone('010-123-4567'))
        for bad in ('', '12345', '02-123-4567', '010-1234-56789', '010-abcd-5678', '+82-10-1234-5678', '010.1234.5678'):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                normalize_phone(bad)

    def test_format_and_mask(self):
        self.assertEqual('010-1234-5678', format_phone('01012345678'))
        self.assertEqual('010-****-5678', mask_phone('01012345678'))
        self.assertEqual('', mask_phone(''))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SignupTest(TestCase):
    def test_signup_logs_in_immediately(self):
        res = signup(self.client, 'newbie', '010-1234-5678')
        self.assertRedirects(res, '/dashboard/')
        user = User.objects.get(username='newbie')
        self.assertTrue(user.is_active)
        self.assertEqual('01012345678', user.profile.phone)
        self.client.logout()
        self.assertTrue(self.client.login(username='newbie', password=PW))

    def test_phone_required_and_validated(self):
        self.assertContains(signup(self.client, 'a1', ''), '전화번호를 입력해 주세요')
        self.assertContains(signup(self.client, 'a2', '02-123-4567'), '휴대폰 번호 형식이 아니에요')
        self.assertFalse(User.objects.filter(username__in=['a1', 'a2']).exists())

    def test_duplicate_phone_rejected_in_any_format(self):
        signup(self.client, 'first', '010-1234-5678')
        self.client.logout()
        res = signup(self.client, 'second', '01012345678')
        self.assertContains(res, '이미 가입된 전화번호')
        self.assertFalse(User.objects.filter(username='second').exists())
        self.assertEqual(1, Profile.objects.count())

    def test_existing_accounts_still_log_in(self):
        User.objects.create_user('old', password='pw-old-12345')  # 예전 방식(관리자 생성 · 프로필 없음)
        self.assertTrue(self.client.login(username='old', password='pw-old-12345'))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PhoneNotExposedTest(TestCase):
    PHONE = '01098765432'

    def setUp(self):
        signup(self.client, 'owner', '010-9876-5432')
        self.owner = User.objects.get(username='owner')
        self.client.logout()
        self.admin = User.objects.create_user('boss', password='pw-boss-12345', is_staff=True, is_superuser=True)
        Post.objects.create(author=self.owner, title='글', text='본문')

    def assert_hidden(self, res):
        body = res.content.decode()
        for form in (self.PHONE, '010-9876-5432', '9876-5432', '98765432'):
            self.assertNotIn(form, body)

    def test_other_users_screens_and_api(self):
        self.client.login(username='boss', password='pw-boss-12345')
        for url in ('/', '/dashboard/', '/records/', '/api_root/', '/admin/blog/profile/',
                    f'/admin/blog/profile/{self.owner.profile.pk}/change/'):
            with self.subTest(url=url):
                self.assert_hidden(self.client.get(url, follow=True))
        token = Token.objects.create(user=self.admin)
        for url in ('/api_root/Post/', '/api/sessions/', '/api/status/'):
            with self.subTest(url=url):
                self.assert_hidden(self.client.get(url, HTTP_AUTHORIZATION=f'Token {token.key}'))
        self.assertContains(self.client.get('/admin/blog/profile/'), '010-****-5432')  # 관리자도 가린 값만

    def test_profile_str_has_no_phone(self):
        self.assertEqual('owner', str(self.owner.profile))


class MigrationDataTest(TestCase):
    """0008: 승인 대기 계정 활성화 · 번호 정규화 · 겹치는 번호 정리."""

    def test_forwards(self):
        pending = User.objects.create_user('pending', password='x', is_active=False)
        Profile.objects.create(user=pending, phone='010-1111-2222')
        dup = User.objects.create_user('dup', password='x')
        Profile.objects.create(user=dup, phone='01011112222x')  # 숫자만 남기면 pending 과 같아짐 (나중 가입)
        banned = User.objects.create_user('banned', password='x', is_active=False)
        User.objects.filter(pk=banned.pk).update(last_login='2026-11-01T00:00:00Z')
        Profile.objects.create(user=banned, phone='010-3333-4444')
        import_module('blog.migrations.0008_profile_phone_unique').forwards(global_apps, None)
        pending.refresh_from_db()
        banned.refresh_from_db()
        self.assertTrue(pending.is_active)       # 승인 대기 → 활성
        self.assertFalse(banned.is_active)       # 관리자가 막은 계정은 그대로
        self.assertEqual('01011112222', Profile.objects.get(user=pending).phone)
        self.assertEqual('', Profile.objects.get(user=dup).phone)   # 나중에 가입한 겹치는 번호는 비움
        self.assertEqual('01033334444', Profile.objects.get(user=banned).phone)
