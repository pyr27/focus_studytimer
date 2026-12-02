"""manage.py seed_demo — 데모 친구 2명 · 7일 세션 · 기록, --friend-of 사용자의 데이터는 절대 건드리지 않음."""
import io
import os
import uuid
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db.models import Sum
from django.test import TestCase
from django.utils import timezone

from blog.models import Post, Profile
from blog.phone import normalize_phone
from study.friends import friend_ids
from study.management.commands.seed_demo import DEMO_USERS
from study.models import Badge, DailyGoal, FocusEvent, Friendship, MeasureState, StudyNote, StudySession

PW = 'demo-test-pass-123'


def seed(*args):
    out = io.StringIO()
    with mock.patch.dict(os.environ, {'DEMO_PASSWORD': PW}):
        call_command('seed_demo', *args, stdout=out)
    return out.getvalue()


class SeedDemoTest(TestCase):
    def setUp(self):
        self.real = User.objects.create_user('pyr5689', password='real-pass-12345')
        Profile.objects.create(user=self.real, phone='01055556666')
        now = timezone.now()
        self.real_session = StudySession.objects.create(
            user=self.real, started_at=now - timedelta(hours=2), ended_at=now - timedelta(hours=1),
            present_sec=3600, distracted_sec=120, client_uuid=uuid.uuid4())
        Post.objects.create(author=self.real, title='내 글', text='원래 내용', published_date=now)
        DailyGoal.objects.create(user=self.real, date=timezone.localdate(), goal_sec=7200)

    def snapshot(self, user):
        """그 사용자의 세션 · 기록 · 메모 · 목표 · 뱃지 · 측정 상태 · 프로필 전체."""
        return {
            'sessions': list(StudySession.objects.filter(user=user).values()),
            'events': list(FocusEvent.objects.filter(user=user).values()),
            'posts': list(Post.objects.filter(author=user).values()),
            'notes': list(StudyNote.objects.filter(user=user).values()),
            'goals': list(DailyGoal.objects.filter(user=user).values()),
            'badges': list(Badge.objects.filter(user=user).values('code')),
            'measure': list(MeasureState.objects.filter(user=user).values()),
            'profile': list(Profile.objects.filter(user=user).values()),
            'user': list(User.objects.filter(pk=user.pk).values('username', 'password', 'is_active', 'last_login')),
        }

    def test_creates_two_demo_accounts_with_week_of_data(self):
        out = seed()
        self.assertNotIn(PW, out)                                         # 비밀번호는 출력하지 않음
        self.assertEqual(sorted(DEMO_USERS), sorted(User.objects.filter(username__startswith='demo').values_list('username', flat=True)))
        today = timezone.localdate()
        for name in DEMO_USERS:
            user = User.objects.get(username=name)
            self.assertIn('demo', user.username)
            self.assertTrue(self.client.login(username=name, password=PW))
            sessions = StudySession.objects.filter(user=user)
            days = {timezone.localdate(s.started_at) for s in sessions}
            self.assertTrue(all(today - timedelta(days=7) <= d <= today for d in days))   # 최근 7일 (새벽엔 어제까지)
            self.assertIn(len(days), (5, 6))                                               # 쉬는 날 1~2일
            totals = [sessions.filter(started_at__date=d).aggregate(t=Sum('focus_sec'))['t'] for d in days]
            self.assertTrue(all(3600 * 0.99 <= t <= 4 * 3600 * 1.01 for t in totals), totals)   # 하루 1~4시간
            self.assertGreater(len(set(round(t) for t in totals)), 1)                      # 날마다 다르게
            self.assertTrue(all(s.distracted_sec > 0 for s in sessions))                   # 딴짓 포함
            self.assertFalse(sessions.filter(ended_at__gt=timezone.now()).exists())         # 미래 세션 없음
            posts = Post.objects.filter(author=user)
            self.assertIn(posts.count(), (2, 3))
            for post in posts:
                self.assertTrue(post.sessions.exists())
                self.assertTrue(all(timezone.localdate(s.started_at) == post.study_date for s in post.sessions.all()))
            with self.assertRaises(ValidationError):                                       # 실제 번호 형식 아님
                normalize_phone(user.profile.phone)

    def test_friend_of_only_adds_friendship(self):
        before = self.snapshot(self.real)
        out = seed('--friend-of', 'pyr5689')
        self.assertIn('pyr5689 님과 친구', out)
        demo_ids = set(User.objects.filter(username__in=DEMO_USERS).values_list('pk', flat=True))
        self.assertEqual(demo_ids, friend_ids(self.real))
        self.assertEqual(before, self.snapshot(self.real))                 # 본인 데이터는 그대로
        self.real_session.refresh_from_db()
        self.assertEqual(3600, self.real_session.present_sec)

    def test_idempotent(self):
        seed('--friend-of', 'pyr5689')
        counts = (StudySession.objects.count(), Post.objects.count(), Friendship.objects.count(), User.objects.count())
        with mock.patch.dict(os.environ, {'DEMO_PASSWORD': ''}):           # 계정이 있으면 비밀번호 필요 없음
            call_command('seed_demo', '--friend-of', 'pyr5689', stdout=io.StringIO())
        self.assertEqual(counts, (StudySession.objects.count(), Post.objects.count(), Friendship.objects.count(),
                                  User.objects.count()))
        self.assertTrue(self.client.login(username='demo_friend1', password=PW))   # 비밀번호도 그대로

    def test_reset_removes_only_demo(self):
        seed('--friend-of', 'pyr5689')
        before = self.snapshot(self.real)
        seed('--reset')
        self.assertFalse(User.objects.filter(username__in=DEMO_USERS).exists())
        self.assertFalse(StudySession.objects.exclude(user=self.real).exists())
        self.assertFalse(Post.objects.exclude(author=self.real).exists())
        self.assertFalse(Friendship.objects.exists())
        self.assertEqual(before, self.snapshot(self.real))

    def test_password_required_from_env_or_prompt(self):
        with mock.patch.dict(os.environ, {'DEMO_PASSWORD': ''}), \
                mock.patch('getpass.getpass', return_value=''), self.assertRaises(CommandError):
            call_command('seed_demo', stdout=io.StringIO())
        self.assertFalse(User.objects.filter(username__in=DEMO_USERS).exists())
        with mock.patch.dict(os.environ, {'DEMO_PASSWORD': ''}), \
                mock.patch('getpass.getpass', return_value='typed-pass-999'):
            call_command('seed_demo', stdout=io.StringIO())
        self.assertTrue(self.client.login(username='demo_friend2', password='typed-pass-999'))

    def test_unknown_friend(self):
        with self.assertRaises(CommandError):
            seed('--friend-of', 'nobody')
        self.assertFalse(User.objects.filter(username__in=DEMO_USERS).exists())
