from django.apps import AppConfig


class StudyConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'study'
    verbose_name = '공부 측정'

    def ready(self):
        from . import signals  # noqa: F401  (세션 저장 · 삭제 → 집계 캐시 무효화)
