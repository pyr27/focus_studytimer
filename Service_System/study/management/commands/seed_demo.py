"""데모용 계정 · 세션 · 친구 관계 (발표 · 캡처용).

    python manage.py seed_demo                    # 비밀번호를 무작위로 만들어 출력
    python manage.py seed_demo --password <값>    # 비밀번호 지정 (저장소에 적지 말 것)
    python manage.py seed_demo --reset            # 데모 계정의 세션 · 친구 관계 · 목표를 지우고 다시 만듦

- 계정: demo(주인공) + demo_minsu · demo_jieun · demo_hyun(친구) + demo_sora(demo 에게 친구 요청 보낸 상태)
- 세션: 최근 14일(오늘 포함, 지금 이전 시각만), 사람마다 공부량이 다르게 — 같은 이름 · 날짜면 같은 값 (다시 실행해도 중복 없음)
- 데모 계정(이름이 demo 로 시작)만 만들고 고친다. 다른 사용자 데이터는 건드리지 않는다
"""
import random
import secrets
import uuid
from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from blog.models import Profile
from study.goals import check_badges
from study.models import DailyGoal, Friendship, StudySession

NS = uuid.UUID('6f1c2a90-5d1b-4c8e-9a51-6b8f0e3d2c11')
DAYS = 14
# (아이디, 데모 전화번호, 하루 평균 순공 시간(시간), 공부하는 날 비율)
PEOPLE = [
    ('demo', '01000000001', 3.2, 0.9),
    ('demo_minsu', '01000000002', 4.1, 0.85),
    ('demo_jieun', '01000000003', 2.6, 0.8),
    ('demo_hyun', '01000000004', 1.6, 0.6),
    ('demo_sora', '01000000005', 2.0, 0.7),
]
FRIENDS = ['demo_minsu', 'demo_jieun', 'demo_hyun']   # demo 와 친구 (수락됨)
PENDING = 'demo_sora'                                  # demo 에게 요청만 보낸 상태


class Command(BaseCommand):
    help = '데모용 계정 · 세션 · 친구 관계를 만든다 (demo* 계정만 건드림)'

    def add_arguments(self, parser):
        parser.add_argument('--password', help='데모 계정 비밀번호 (생략하면 무작위로 만들어 출력)')
        parser.add_argument('--reset', action='store_true', help='데모 계정의 세션 · 친구 관계를 지우고 다시 만듦')

    @transaction.atomic
    def handle(self, *args, **opts):
        User = get_user_model()
        password = opts['password'] or secrets.token_urlsafe(9)
        now = timezone.localtime()
        users, new_accounts = {}, 0
        for name, phone, *_ in PEOPLE:
            user, created = User.objects.get_or_create(username=name)
            new_accounts += created
            if created or opts['password']:
                user.set_password(password)
                user.is_active = True
                user.save()
            users[name] = user
            taken = Profile.objects.filter(phone=phone).exclude(user=user).exists()
            Profile.objects.update_or_create(user=user, defaults={'phone': '' if taken else phone})
        demo_ids = [u.pk for u in users.values()]
        if opts['reset']:
            StudySession.objects.filter(user_id__in=demo_ids).delete()
            Friendship.objects.filter(requester_id__in=demo_ids, recipient_id__in=demo_ids).delete()
            self.reset_extra(demo_ids)

        made = 0
        for name, _, avg_h, ratio in PEOPLE:
            rng = random.Random(name)
            for back in range(DAYS - 1, -1, -1):
                day = (now - timedelta(days=back)).date()
                if rng.random() > ratio:
                    continue
                total = max(0.3, rng.gauss(avg_h, avg_h * 0.35)) * 3600   # 그날 순공 목표 (초)
                parts = rng.choice([1, 2, 2, 3])
                start = timezone.make_aware(datetime.combine(day, datetime.min.time()) + timedelta(hours=rng.uniform(9, 11)))
                for i in range(parts):
                    focus = total / parts
                    distracted = focus * rng.uniform(0.04, 0.15)
                    present = focus + distracted
                    end = start + timedelta(seconds=present)
                    if end > now:      # 오늘은 지금 이전에 끝난 세션만
                        break
                    _, created = StudySession.objects.get_or_create(
                        client_uuid=uuid.uuid5(NS, f'{name}:{day}:{i}'),
                        defaults={'user': users[name], 'started_at': start, 'ended_at': end,
                                  'present_sec': round(present, 1), 'distracted_sec': round(distracted, 1)})
                    made += created
                    start = end + timedelta(minutes=rng.uniform(20, 90))

        demo = users['demo']
        for name in FRIENDS:
            other = users[name]
            f = Friendship.objects.filter(requester=demo, recipient=other).first() \
                or Friendship.objects.filter(requester=other, recipient=demo).first()
            if f is None:
                Friendship.objects.create(requester=demo, recipient=other, status=Friendship.ACCEPTED, accepted_at=now)
            elif f.status != Friendship.ACCEPTED:
                f.status, f.accepted_at = Friendship.ACCEPTED, now
                f.save(update_fields=['status', 'accepted_at'])
        sora = users[PENDING]
        if not Friendship.objects.filter(requester=sora, recipient=demo).exists() and \
                not Friendship.objects.filter(requester=demo, recipient=sora).exists():
            Friendship.objects.create(requester=sora, recipient=demo)
        self.seed_extra(users, now)

        self.stdout.write(self.style.SUCCESS(
            f'데모 계정 {len(users)}개 · 새 세션 {made}개 · 친구 {len(FRIENDS)}명 + 받은 요청 1건'))
        if opts['password'] or new_accounts == len(users):
            self.stdout.write(f'로그인: demo / {password}  (데모 계정 모두 같은 비밀번호)')
        elif new_accounts:
            self.stdout.write(f'새로 만든 데모 계정 비밀번호: {password} — 기존 데모 계정은 비밀번호를 바꾸지 않았어요')
        else:
            self.stdout.write('기존 데모 계정의 비밀번호는 그대로예요 (바꾸려면 --password)')

    def reset_extra(self, demo_ids):
        DailyGoal.objects.filter(user_id__in=demo_ids).delete()

    def seed_extra(self, users, now):
        """일일 목표 (14일 전부터, 사람마다 평균보다 조금 낮게 → 달성한 날 · 못 한 날이 섞임) + 뱃지 판정."""
        first = (now - timedelta(days=DAYS - 1)).date()
        for name, _, avg_h, _ in PEOPLE:
            goal_sec = int(round(avg_h * 0.8 * 2) / 2 * 3600)  # 30분 단위
            DailyGoal.objects.get_or_create(user=users[name], date=first, defaults={'goal_sec': goal_sec})
            check_badges(users[name])
