import uuid as uuid_lib
from pathlib import Path

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class StudySession(models.Model):
    """Edge 가 세션 종료 시 올리는 측정 결과 1건. client_uuid 로 재전송 시 중복 생성을 막는다."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='study_sessions')
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField()
    present_sec = models.FloatField(validators=[MinValueValidator(0)])
    distracted_sec = models.FloatField(default=0, validators=[MinValueValidator(0)])
    focus_sec = models.FloatField(validators=[MinValueValidator(0)])  # = present_sec - distracted_sec (서버 계산)
    client_uuid = models.UUIDField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-started_at']
        indexes = [models.Index(fields=['user', 'started_at'])]

    def save(self, *args, **kwargs):
        self.focus_sec = round(max(0.0, self.present_sec - self.distracted_sec), 3)  # 11.7-2.9 → 8.8 (부동소수 꼬리 제거)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.user} {self.started_at:%Y-%m-%d %H:%M} focus {self.focus_sec:.0f}s'


class MeasureState(models.Model):
    """사용자별 측정 제어값(앱 · 웹 → Edge)과 Edge 실시간 상태(Edge → 앱 · 웹). 사용자당 1행.

    얼굴 영상은 Edge(PC) 안에서만 처리하고, 여기에는 상태 문자열과 누적 시간만 저장한다.
    """

    IDLE, PRESENT, DISTRACTED = 'IDLE', 'PRESENT', 'DISTRACTED'
    STATE_CHOICES = [(IDLE, '자리 비움'), (PRESENT, '공부 중'), (DISTRACTED, '딴짓')]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='measure_state')
    # 제어 (GET/PUT /api/control/) — 기본은 꺼짐: 사용자가 '측정 시작'을 눌러야 Edge 가 얼굴 식별을 시작
    enabled = models.BooleanField(default=False)
    enabled_changed_at = models.DateTimeField(null=True, blank=True)
    # 실시간 상태 (PUT /api/status/, Edge 가 5초마다)
    state = models.CharField(max_length=12, choices=STATE_CHOICES, default=IDLE)
    measuring = models.BooleanField(default=False)  # Edge 가 실제로 측정 중인지 (제어값 반영 결과)
    session_started_at = models.DateTimeField(null=True, blank=True)
    present_sec = models.FloatField(default=0, validators=[MinValueValidator(0)])
    distracted_sec = models.FloatField(default=0, validators=[MinValueValidator(0)])
    focus_sec = models.FloatField(default=0, validators=[MinValueValidator(0)])
    reported_at = models.DateTimeField(null=True, blank=True)
    # Edge 안내 문구 (예: 본인 얼굴을 30초 넘게 못 알아봄 → 재등록 안내). 대시보드 · 앱에 표시, 없으면 ''
    hint = models.CharField(max_length=200, blank=True, default='')

    def __str__(self):
        return f'{self.user} enabled={self.enabled} state={self.state}'

    @classmethod
    def for_user(cls, user):
        obj, _ = cls.objects.get_or_create(user=user)
        return obj


class FocusEvent(models.Model):
    """상태 전이 이벤트. 세션 진행 중에 먼저 올라오므로 session_uuid 로 들고 있다가 세션이 생기면 연결한다."""

    PRESENT_START = 'present_start'
    PRESENT_END = 'present_end'
    DISTRACTED_START = 'distracted_start'
    DISTRACTED_END = 'distracted_end'
    TYPE_CHOICES = [
        (PRESENT_START, '착석 시작'),
        (PRESENT_END, '착석 종료'),
        (DISTRACTED_START, '딴짓 시작'),
        (DISTRACTED_END, '딴짓 종료'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='focus_events')
    session = models.ForeignKey(StudySession, on_delete=models.SET_NULL, null=True, blank=True, related_name='events')
    session_uuid = models.UUIDField(null=True, blank=True, db_index=True)  # 소속 세션의 client_uuid
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-at']
        indexes = [models.Index(fields=['user', 'at'])]

    def __str__(self):
        return f'{self.user} {self.type} {self.at:%Y-%m-%d %H:%M:%S}'


def note_image_path(instance, filename):
    """notes/<user id>/<무작위 uuid>.<확장자> — 원래 파일 이름 · 날짜가 URL 에 드러나지 않게."""
    ext = Path(filename).suffix.lower()[:5] or '.jpg'
    return f'notes/{instance.user_id}/{uuid_lib.uuid4().hex}{ext}'


class StudyNote(models.Model):
    """하루 공부 기록 (S5). 사용자 · 날짜당 1개. tags 는 앱이 사진에서 ML Kit 로 뽑은 라벨 (사용자가 고칠 수 있음)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='study_notes')
    date = models.DateField()
    content = models.TextField(blank=True, default='')
    image = models.ImageField(upload_to=note_image_path, blank=True, null=True)
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date']
        constraints = [models.UniqueConstraint(fields=['user', 'date'], name='unique_note_per_user_date')]

    def __str__(self):
        return f'{self.user} {self.date} {self.content[:20]}'


# ---------------------------------------------------------------------- 친구 (S4, 랭킹 #21 의 전제)
class Friendship(models.Model):
    """친구 요청 1건. requester → recipient 로 보내고 recipient 가 수락하면 status=accepted (양쪽 모두 친구).
    거절 · 삭제 · 요청 취소는 행을 지운다 (다시 요청할 수 있게). 두 사람 사이에는 방향과 관계없이 1행만 둔다."""
    PENDING, ACCEPTED = 'pending', 'accepted'
    STATUS_CHOICES = [(PENDING, '요청 중'), (ACCEPTED, '친구')]

    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='friend_requests_sent')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name='friend_requests_received')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    via_invite = models.BooleanField(default=False)  # 초대 링크로 맺어진 관계
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['requester', 'recipient'], name='unique_friendship_pair'),
            models.CheckConstraint(condition=~models.Q(requester=models.F('recipient')), name='no_self_friendship'),
        ]
        indexes = [models.Index(fields=['recipient', 'status']), models.Index(fields=['requester', 'status'])]

    def __str__(self):
        return f'{self.requester} → {self.recipient} ({self.status})'

    def other(self, user):
        return self.recipient if self.requester_id == user.pk else self.requester


class FriendInvite(models.Model):
    """초대 링크. token 은 추측할 수 없는 무작위 값, expires_at 이 지나면 무효, 한 번 수락되면 끝 (used_by)."""
    token = models.CharField(max_length=64, unique=True)
    inviter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='friend_invites')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name='+')
    used_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.inviter} 초대 (~{self.expires_at:%Y-%m-%d %H:%M})'


class PhoneSearch(models.Model):
    """전화번호로 친구 찾기 시도 기록 — 사용자별 요청 횟수 제한 (번호를 대입해 찾아내지 못하게). 번호 자체는 저장하지 않는다."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    at = models.DateTimeField(auto_now_add=True, db_index=True)


# ---------------------------------------------------------------------- 목표 · 뱃지 (S3, #20)
class DailyGoal(models.Model):
    """일일 목표 순공시간. date 부터 다음 변경 전까지 적용 (지난 날의 달성 여부는 그때의 목표로 판정).
    goal_sec = 0 은 '목표 없음'."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='daily_goals')
    date = models.DateField()
    goal_sec = models.PositiveIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'date'], name='unique_goal_per_day')]
        ordering = ['-date']

    def __str__(self):
        return f'{self.user} {self.date} 목표 {self.goal_sec // 60}분'


class Badge(models.Model):
    """서버가 조건을 판정해 준 뱃지 (study/goals.py BADGES). 한 번 받으면 유지."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='badges')
    code = models.CharField(max_length=32)
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'code'], name='unique_badge_per_user')]

    def __str__(self):
        return f'{self.user} {self.code}'
