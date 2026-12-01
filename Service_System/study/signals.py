"""세션이 생기거나 바뀌거나 지워지면 그 사용자의 일/월 집계 캐시를 무효화한다 (S2).
API POST 뿐 아니라 admin 수정 · 삭제도 같은 경로로 처리된다.
세션이 저장되면 뱃지 조건도 다시 판정한다 (#20) — 판정이 실패해도 세션 저장(Edge 전송)은 실패시키지 않는다."""
import logging

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import StudySession
from .stats import invalidate_stats

log = logging.getLogger(__name__)


@receiver(post_save, sender=StudySession)
@receiver(post_delete, sender=StudySession)
def _invalidate_user_stats(sender, instance, **kwargs):
    invalidate_stats(instance.user_id)


@receiver(post_save, sender=StudySession)
def _check_badges(sender, instance, **kwargs):
    from .goals import check_badges
    try:
        check_badges(instance.user)
    except Exception:  # noqa: BLE001 — 뱃지는 부가 기능, 세션 저장은 계속
        log.exception('badge check failed for user %s', instance.user_id)
