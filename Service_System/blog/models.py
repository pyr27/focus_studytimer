from django.db import models
from django.db.models import Q
from django.utils import timezone

class Post(models.Model):
    author = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    text = models.TextField()
    created_date = models.DateTimeField(default=timezone.now)
    published_date = models.DateTimeField(blank=True, null=True)
    image = models.ImageField(upload_to='images/%Y/%m/%d/', default='images/default_error.png')
    # 스터디 기록 ↔ 측정 구간 (선택 항목 — 예전 글 · Edge 게시 · 앱 업로드는 비어 있어도 그대로 동작)
    study_date = models.DateField(null=True, blank=True)   # 기록한 공부 날짜 (없으면 게시일)
    sessions = models.ManyToManyField('study.StudySession', blank=True, related_name='posts')

    class Meta:
        ordering = ['-published_date']  # 최신 게시글이 먼저 오도록

    def publish(self):
        self.published_date = timezone.now()
        self.save()

    def __str__(self):
        return self.title


class Profile(models.Model):
    """회원가입 때 받은 전화번호 (숫자만, blog/phone.py). 친구 찾기 · 중복 가입 방지에만 쓰고 본인 외에는 보여 주지 않는다."""
    user = models.OneToOneField('auth.User', on_delete=models.CASCADE)
    phone = models.CharField(max_length=20, blank=True)

    class Meta:
        constraints = [
            # 같은 번호로 두 번 가입 불가 (빈 값은 예외: 관리자가 만든 계정 · 정규화 중 겹친 예전 번호)
            models.UniqueConstraint(fields=['phone'], condition=~Q(phone=''), name='unique_profile_phone'),
        ]

    def __str__(self):
        return self.user.username  # 전화번호는 넣지 않는다 (관리자 화면 · 로그에 노출 방지)