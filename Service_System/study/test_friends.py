"""4단계 친구: 전화번호 찾기(정확히 일치 · 표시 이름만 · 횟수 제한) · 요청/수락/거절/삭제 · 초대 링크 · 비노출."""
import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from blog.models import Profile
from study import friends
from study.models import FriendInvite, Friendship, PhoneSearch

PHONES = {'me': '01011110000', 'ann': '01022220000', 'bob': '01033330000', 'eve': '01099990000'}


def make_users():
    users = {}
    for name, phone in PHONES.items():
        users[name] = User.objects.create_user(name, password=f'pw-{name}-12345')
        Profile.objects.create(user=users[name], phone=phone)
    return users


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FriendsApiTest(TestCase):
    def setUp(self):
        self.u = make_users()
        self.api = {name: self.client_for(user) for name, user in self.u.items()}

    def client_for(self, user):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=user).key}')
        return c

    def search(self, who, phone):
        return self.api[who].post('/api/friends/search/', {'phone': phone}, format='json')

    def befriend(self, a, b):
        target = self.search(a, PHONES[b]).json()['target']
        fid = self.api[a].post('/api/friends/requests/', {'target': target}, format='json').json()['id']
        self.assertEqual(200, self.api[b].post(f'/api/friends/requests/{fid}/accept/').status_code)
        return fid

    # ------------------------------------------------------------------ 찾기
    def test_search_exact_match_only_display_name(self):
        res = self.search('me', '010-2222-0000')
        self.assertEqual(200, res.status_code)
        body = res.json()
        self.assertTrue(body['found'])
        self.assertEqual('ann', body['display_name'])
        self.assertEqual({'found', 'display_name', 'relation', 'target', 'searches_left'}, set(body))
        raw = json.dumps(body)
        self.assertNotIn(PHONES['ann'], raw)
        self.assertNotIn(f'"id": {self.u["ann"].pk}', raw)
        self.assertFalse(self.search('me', '010-2222-0001').json()['found'])   # 한 자리 달라도 못 찾음
        self.assertEqual(400, self.search('me', '2222').status_code)           # 일부 번호는 형식 오류

    def test_search_rate_limited(self):
        for i in range(friends.SEARCH_LIMIT):
            self.assertEqual(200, self.search('me', f'0105555{i:04d}').status_code)
        res = self.search('me', PHONES['ann'])
        self.assertEqual(429, res.status_code)
        self.assertIn('1시간에', res.json()['detail'])
        self.assertTrue(int(res['Retry-After']) > 0)
        self.assertEqual(200, self.search('ann', PHONES['me']).status_code)    # 다른 사용자는 별개
        PhoneSearch.objects.filter(user=self.u['me']).update(at=timezone.now() - timedelta(hours=2))
        self.assertEqual(200, self.search('me', PHONES['ann']).status_code)    # 1시간 지나면 다시

    def test_invalid_format_not_counted(self):
        self.search('me', 'abc')
        self.assertEqual(friends.SEARCH_LIMIT, self.api['me'].get('/api/friends/').json()['searches_left'])

    def test_inactive_and_self(self):
        User.objects.filter(pk=self.u['eve'].pk).update(is_active=False)
        self.assertFalse(self.search('me', PHONES['eve']).json()['found'])
        body = self.search('me', PHONES['me']).json()
        self.assertEqual('self', body['relation'])
        self.assertNotIn('target', body)

    def test_target_tampered_or_expired(self):
        res = self.api['me'].post('/api/friends/requests/', {'target': 'forged'}, format='json')
        self.assertEqual(400, res.status_code)
        target = self.search('me', PHONES['ann']).json()['target']
        with mock.patch.object(friends, 'TARGET_MAX_AGE', -1):
            res = self.api['me'].post('/api/friends/requests/', {'target': target}, format='json')
        self.assertIn('만료', res.json()['detail'])

    # ------------------------------------------------------------------ 요청 · 수락 · 거절 · 삭제
    def test_request_accept_flow(self):
        target = self.search('me', PHONES['ann']).json()['target']
        res = self.api['me'].post('/api/friends/requests/', {'target': target}, format='json')
        self.assertEqual(201, res.status_code)
        fid = res.json()['id']
        self.assertEqual('pending', res.json()['status'])
        self.assertEqual(['ann'], [x['display_name'] for x in self.api['me'].get('/api/friends/').json()['sent']])
        self.assertEqual(['me'], [x['display_name'] for x in self.api['ann'].get('/api/friends/').json()['received']])
        self.assertEqual(404, self.api['me'].post(f'/api/friends/requests/{fid}/accept/').status_code)   # 보낸 사람은 수락 불가
        self.assertEqual(404, self.api['bob'].post(f'/api/friends/requests/{fid}/accept/').status_code)  # 제3자
        self.assertEqual(200, self.api['ann'].post(f'/api/friends/requests/{fid}/accept/').status_code)
        self.assertEqual(friends.friend_ids(self.u['me']), {self.u['ann'].pk})
        self.assertEqual(friends.friend_ids(self.u['ann']), {self.u['me'].pk})
        self.assertEqual(400, self.api['me'].post('/api/friends/requests/', {
            'target': self.search('me', PHONES['ann']).json().get('target', 'x')}, format='json').status_code)

    def test_reject_and_remove(self):
        target = self.search('me', PHONES['bob']).json()['target']
        fid = self.api['me'].post('/api/friends/requests/', {'target': target}, format='json').json()['id']
        self.assertEqual(204, self.api['bob'].post(f'/api/friends/requests/{fid}/reject/').status_code)
        self.assertFalse(Friendship.objects.exists())
        fid = self.befriend('me', 'bob')
        self.assertEqual(404, self.api['ann'].delete(f'/api/friends/{fid}/').status_code)  # 제3자는 못 지움
        self.assertEqual(204, self.api['bob'].delete(f'/api/friends/{fid}/').status_code)
        self.assertEqual(set(), friends.friend_ids(self.u['me']))

    def test_cancel_sent_request(self):
        target = self.search('me', PHONES['bob']).json()['target']
        fid = self.api['me'].post('/api/friends/requests/', {'target': target}, format='json').json()['id']
        self.assertEqual(400, self.api['bob'].delete(f'/api/friends/{fid}/').status_code)  # 받은 쪽은 거절로
        self.assertEqual(204, self.api['me'].delete(f'/api/friends/{fid}/').status_code)

    def test_mutual_request_becomes_friends(self):
        t1 = self.search('me', PHONES['ann']).json()['target']
        self.api['me'].post('/api/friends/requests/', {'target': t1}, format='json')
        body = self.search('ann', PHONES['me']).json()
        self.assertEqual('received', body['relation'])
        res = self.api['ann'].post('/api/friends/requests/', {'target': body['target']}, format='json')
        self.assertEqual('accepted', res.json()['status'])
        self.assertEqual(1, Friendship.objects.count())

    def test_unknown_action_404_and_token_required(self):
        self.assertEqual(404, self.api['me'].post('/api/friends/requests/1/hack/').status_code)
        anon = APIClient()
        for method, url in (('get', '/api/friends/'), ('post', '/api/friends/search/'), ('post', '/api/friends/invites/')):
            with self.subTest(url=url):
                self.assertEqual(401, getattr(anon, method)(url).status_code)

    # ------------------------------------------------------------------ 초대 링크
    def test_invite_flow(self):
        res = self.api['me'].post('/api/friends/invites/')
        self.assertEqual(201, res.status_code)
        token, url = res.json()['token'], res.json()['url']
        self.assertGreaterEqual(len(token), 40)                                  # secrets.token_urlsafe(32)
        self.assertTrue(url.endswith(f'/friends/invite/{token}/'))
        invite = FriendInvite.objects.get(token=token)
        self.assertAlmostEqual((invite.expires_at - invite.created_at).total_seconds(),
                               friends.INVITE_TTL.total_seconds(), delta=5)
        self.assertEqual('me', self.api['bob'].get(f'/api/friends/invites/{token}/').json()['inviter'])
        self.assertEqual(400, self.api['me'].post(f'/api/friends/invites/{token}/accept/').status_code)  # 내 링크
        res = self.api['bob'].post(f'/api/friends/invites/{token}/accept/')
        self.assertEqual('accepted', res.json()['status'])
        self.assertIn(self.u['bob'].pk, friends.friend_ids(self.u['me']))
        res = self.api['ann'].post(f'/api/friends/invites/{token}/accept/')   # 한 번만
        self.assertEqual(410, res.status_code)
        self.assertNotIn(self.u['ann'].pk, friends.friend_ids(self.u['me']))

    def test_invite_expired_or_unknown(self):
        invite = friends.create_invite(self.u['me'])
        FriendInvite.objects.filter(pk=invite.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        res = self.api['bob'].post(f'/api/friends/invites/{invite.token}/accept/')
        self.assertEqual(410, res.status_code)
        self.assertIn('만료', res.json()['detail'])
        self.assertEqual(404, self.api['bob'].get('/api/friends/invites/guess123/').status_code)
        self.assertNotEqual(invite.token, friends.create_invite(self.u['me']).token)

    # ------------------------------------------------------------------ 비노출
    def test_overview_has_no_phones_or_user_ids_of_others(self):
        self.befriend('me', 'ann')
        body = self.api['me'].get('/api/friends/').json()
        self.assertEqual('010-1111-0000', body['my_phone'])                     # 내 번호는 나에게만
        raw = json.dumps(body)
        self.assertNotIn(PHONES['ann'], raw)
        self.assertNotIn('2222', raw)
        self.assertEqual({'id', 'display_name', 'since'}, set(body['friends'][0]))
        self.assertNotEqual(self.u['ann'].pk, body['friends'][0]['id'])  # id 는 관계 id (사용자 id 아님)

    def test_set_my_phone(self):
        res = self.api['me'].put('/api/friends/phone/', {'phone': PHONES['ann']}, format='json')
        self.assertEqual(400, res.status_code)                                   # 남의 번호
        res = self.api['me'].put('/api/friends/phone/', {'phone': '010-4444-0000'}, format='json')
        self.assertEqual('010-4444-0000', res.json()['my_phone'])
        admin = User.objects.create_user('noprofile', password='x')
        self.assertEqual('010-7777-0000', friends.set_my_phone(admin, '01077770000'))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FriendsWebTest(TestCase):
    def setUp(self):
        self.u = make_users()

    def login(self, name):
        self.client.login(username=name, password=f'pw-{name}-12345')

    def test_page_requires_login(self):
        self.assertRedirects(self.client.get('/friends/'), '/accounts/login/?next=/friends/')

    def test_search_request_accept_via_web(self):
        self.login('me')
        res = self.client.post('/friends/search/', {'phone': '010-2222-0000'}, follow=True)
        self.assertContains(res, 'ann')
        self.assertContains(res, '친구 요청')
        self.assertNotContains(res, '010-2222-0000')
        self.assertNotContains(res, PHONES['ann'])
        target = res.context['result']['target']
        res = self.client.post('/friends/request/', {'target': target}, follow=True)
        self.assertContains(res, 'ann 님에게 친구 요청을 보냈어요')
        fid = Friendship.objects.get().pk
        self.client.logout()
        self.login('ann')
        res = self.client.get('/friends/')
        self.assertContains(res, f'/friends/{fid}/accept/')
        res = self.client.post(f'/friends/{fid}/accept/', follow=True)
        self.assertContains(res, 'me 님과 친구가 되었어요')
        self.assertEqual(['me'], [f['display_name'] for f in res.context['friends']])

    def test_actions_need_post_and_known_names(self):
        self.login('me')
        self.assertEqual(405, self.client.get('/friends/search/').status_code)
        self.assertEqual(404, self.client.post('/friends/hack/').status_code)
        self.assertEqual(404, self.client.post('/friends/1/search/').status_code)

    def test_invite_link_page(self):
        self.login('me')
        res = self.client.post('/friends/invite/', follow=True)
        url = res.context['invite']['url']
        self.assertContains(res, 'id="copy-invite"')
        path = url.split('testserver')[1]
        self.client.logout()
        res = self.client.get(path)
        self.assertRedirects(res, f'/accounts/login/?next={path}')              # 비로그인 → 로그인 뒤 돌아옴
        # 가입하면서 들어와도 초대 화면으로 돌아온다
        res = self.client.post(f'/signup/?next={path}', {'username': 'newbie', 'password1': 'Str0ng!pass',
                                                          'password2': 'Str0ng!pass', 'phone': '010-6666-0000',
                                                          'next': path})
        self.assertRedirects(res, path)
        self.assertContains(self.client.get(path), 'me</strong> 님이 친구 초대를 보냈어요')
        res = self.client.post(path, {'decision': 'accept'}, follow=True)
        self.assertContains(res, 'me 님과 친구가 되었어요')
        self.assertContains(self.client.get(path), '이미 사용된 초대 링크')

    def test_signup_next_rejects_external(self):
        res = self.client.post('/signup/', {'username': 'x1', 'password1': 'Str0ng!pass', 'password2': 'Str0ng!pass',
                                            'phone': '010-6666-1111', 'next': 'https://evil.example/'})
        self.assertRedirects(res, '/dashboard/')

    def test_my_phone_shown_only_to_me(self):
        self.login('me')
        self.assertContains(self.client.get('/friends/'), 'value="010-1111-0000"')
        self.client.logout()
        self.login('ann')
        html = self.client.get('/friends/').content.decode()
        self.assertNotIn('1111-0000', html)
