"""세션이 생기거나 바뀌거나 지워지면 그 사용자의 일/월 집계 캐시를 무효화한다 (S2).
API POST 뿐 아니라 admin 수정 · 삭제도 같은 경로로 처리된다."""
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import StudySession
from .stats import invalidate_stats


@receiver(post_save, sender=StudySession)
@receiver(post_delete, sender=StudySession)
def _invalidate_user_stats(sender, instance, **kwargs):
    invalidate_stats(instance.user_id)
