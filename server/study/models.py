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


class FocusEvent(models.Model):
    """상태 전이 이벤트. 세션 진행 중에 먼저 올라오므로 session_uuid 로 들고 있다가 세션이 생기면 연결한다."""

    PRESENT_START = 'present_start'
    PRESENT_END = 'present_end'
    DISTRACTED_START = 'distracted_start'
    DISTRACTED_END = 'distracted_end'
    TYPE_CHOICES = [
        (PRESENT_START, '재석 시작'),
        (PRESENT_END, '재석 종료'),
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
