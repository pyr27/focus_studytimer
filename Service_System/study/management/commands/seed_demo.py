"""데모 친구 계정 · 세션 · 스터디 기록 (발표 · 캡처용).

    python manage.py seed_demo --friend-of pyr5689     # 데모 계정 2개 + pyr5689 와 친구
    python manage.py seed_demo                          # 데모 계정만
    python manage.py seed_demo --reset                  # 데모 계정과 그 데이터만 삭제

- 계정: demo_friend1 · demo_friend2 (이름 자체가 데모 계정임을 드러낸다)
- 비밀번호: 환경변수 DEMO_PASSWORD 또는 실행할 때 입력 (코드 · 저장소에 넣지 않는다). 이미 있는 계정의 비밀번호는 바꾸지 않음
- 데이터: 최근 7일 측정 세션(하루 1~4시간, 날마다 다르게, 딴짓 포함, 세션 없는 날 1~2일) + 스터디 기록 2~3건(그날 세션 연결)
  같은 계정 · 날짜면 같은 값 → 여러 번 실행해도 중복 없음
- 전화번호: 실제 번호 형식이 아닌 값(demo-friend1) → 친구 찾기로는 나오지 않는다
- --friend-of 로 지정한 사용자와는 친구 관계만 맺는다. 그 사용자의 세션 · 기록 · 목표 · 통계는 만들거나 고치지 않는다
"""
import getpass
import os
import random
import uuid
from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from blog.models import Post, Profile
from study.goals import check_badges
from study.models import Friendship, StudySession

NS = uuid.UUID('6f1c2a90-5d1b-4c8e-9a51-6b8f0e3d2c11')
DAYS = 7
EARLY_MORNING_HOURS = 5
DEMO_USERS = ['demo_friend1', 'demo_friend2']
RECORD_TOPICS = ['자료구조 복습', '알고리즘 문제 풀이', '모바일 프로젝트 정리', '영어 단어', '운영체제 강의 정리']


def demo_plan(username, today):
    """계정별 7일 계획 [(날짜, 그날 순공 목표 초 또는 0)] — 이름으로 정해지는 난수라 매번 같다.
    세션 없는 날 1~2일(오늘 제외), 나머지는 1~4시간."""
    rng = random.Random(f'focus-demo:{username}')
    days = [today - timedelta(days=back) for back in range(DAYS - 1, -1, -1)]
    off = set(rng.sample(range(DAYS - 1), rng.choice([1, 2])))
    return [(d, 0 if i in off else int(rng.uniform(1.0, 4.0) * 3600)) for i, d in enumerate(days)]


class Command(BaseCommand):
    help = '데모 친구 계정(demo_friend1 · demo_friend2)과 7일치 세션 · 스터디 기록을 만든다'

    def add_arguments(self, parser):
        parser.add_argument('--friend-of', metavar='USERNAME',
                            help='이 사용자와 데모 계정을 친구로 맺는다 (그 사용자의 데이터는 건드리지 않음)')
        parser.add_argument('--reset', action='store_true', help='데모 계정과 그 데이터만 삭제하고 끝낸다')

    def handle(self, *args, **opts):
        User = get_user_model()
        if opts['reset']:
            n, _ = User.objects.filter(username__in=DEMO_USERS).delete()
            self.stdout.write(self.style.SUCCESS(f'데모 계정과 그 데이터를 삭제했어요 (삭제된 행 {n}개).'))
            return

        friend = None
        if opts['friend_of']:
            friend = User.objects.filter(username=opts['friend_of']).first()
            if friend is None:
                raise CommandError(f"사용자 '{opts['friend_of']}' 를 찾을 수 없어요.")
            if friend.username in DEMO_USERS:
                raise CommandError('데모 계정끼리는 --friend-of 로 지정할 수 없어요.')

        missing = [u for u in DEMO_USERS if not User.objects.filter(username=u).exists()]
        password = self.get_password() if missing else None

        made_sessions = made_posts = 0
        today = timezone.localdate()
        with transaction.atomic():
            for username in DEMO_USERS:
                user, created = User.objects.get_or_create(username=username, defaults={'first_name': '데모 친구'})
                if created:
                    user.set_password(password)
                    user.save()
                Profile.objects.get_or_create(user=user, defaults={'phone': username.replace('_', '-')})  # 번호 형식 아님
                s, p = self.seed_user(user, today)
                made_sessions += s
                made_posts += p
                check_badges(user)
                if friend is not None:
                    self.befriend(user, friend)

        self.stdout.write(self.style.SUCCESS(
            f'데모 계정 {len(DEMO_USERS)}개 (새로 만든 계정 {len(missing)}개) · 새 세션 {made_sessions}개 · 새 기록 {made_posts}건'
            + (f' · {friend.username} 님과 친구' if friend else '')))
        if missing:
            self.stdout.write('새 계정 비밀번호는 입력한 값(또는 DEMO_PASSWORD)이에요. 화면에 출력하지 않아요.')

    def get_password(self):
        password = os.environ.get('DEMO_PASSWORD', '')
        if not password:
            try:
                password = getpass.getpass('데모 계정 비밀번호 (DEMO_PASSWORD 환경변수로도 줄 수 있어요): ')
            except (EOFError, KeyboardInterrupt):
                password = ''
        if len(password) < 8:
            raise CommandError('데모 계정 비밀번호가 필요해요 (8자 이상). DEMO_PASSWORD 환경변수 또는 입력으로 주세요.')
        return password

    def seed_user(self, user, today):
        """데모 계정 한 명의 세션 · 기록 (이미 있으면 건너뜀) → (새 세션 수, 새 기록 수)."""
        rng = random.Random(f'focus-demo-sessions:{user.username}')
        now = timezone.localtime()
        made = 0
        studied = []
        # 새벽(05시 전)에는 오늘 세션을 넣을 시간이 없어 앞날로 밀려 하루가 겹친다 → 7일을 어제까지로
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        last_day = today if now - midnight >= timedelta(hours=EARLY_MORNING_HOURS) else today - timedelta(days=1)
        for day, target in demo_plan(user.username, last_day):
            if not target:
                continue
            parts = rng.choice([1, 2, 3, 4])
            gaps = [rng.choice([3, 5, 8, 25, 60]) for _ in range(parts)]   # 10분 이하면 한 묶음으로 보임
            plan = []
            for i in range(parts):
                focus = target / parts
                distracted = focus * rng.uniform(0.03, 0.15)
                plan.append((focus + distracted, distracted))
            span = sum(p for p, _ in plan) + sum(gaps[:-1]) * 60
            start = timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=rng.uniform(9, 14)))
            if day == today:  # 오늘은 지금보다 먼저 끝나도록 앞으로 당긴다
                start = min(start, now - timedelta(seconds=span + 600))
            day_sessions = []
            for i, (present, distracted) in enumerate(plan):
                end = start + timedelta(seconds=present)
                session, created = StudySession.objects.get_or_create(
                    client_uuid=uuid.uuid5(NS, f'{user.username}:{day}:{i}'),
                    defaults={'user': user, 'started_at': start, 'ended_at': end,
                              'present_sec': round(present, 1), 'distracted_sec': round(distracted, 1)})
                made += created
                if session.user_id == user.pk:
                    day_sessions.append(session)
                start = end + timedelta(minutes=gaps[i])
            studied.append((day, day_sessions))

        posts = 0
        count = 2 + (rng.random() < 0.5)
        for j, (day, sessions) in enumerate(studied[-count:]):
            title = f'{day.month}월 {day.day}일 {RECORD_TOPICS[(j + len(user.username)) % len(RECORD_TOPICS)]}'
            written = now if day == today else timezone.make_aware(
                datetime.combine(day, datetime.min.time()) + timedelta(hours=22))
            post, created = Post.objects.get_or_create(
                author=user, title=title,
                defaults={'text': f'[데모 기록] {title} — 핵심 개념을 정리하고 예제를 다시 풀었다.\n내일은 틀린 문제 위주로 복습할 것.',
                          'study_date': day, 'published_date': written})
            if created:
                post.sessions.set(sessions)
                posts += 1
        return made, posts

    def befriend(self, demo, friend):
        f = (Friendship.objects.filter(requester=demo, recipient=friend).first()
             or Friendship.objects.filter(requester=friend, recipient=demo).first())
        if f is None:
            Friendship.objects.create(requester=demo, recipient=friend, status=Friendship.ACCEPTED,
                                      accepted_at=timezone.now())
        elif f.status != Friendship.ACCEPTED:
            f.status, f.accepted_at = Friendship.ACCEPTED, timezone.now()
            f.save(update_fields=['status', 'accepted_at'])
