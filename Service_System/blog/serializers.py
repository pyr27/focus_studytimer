from blog.models import Post
from rest_framework import serializers

from study.models import StudySession


class LinkedSessionSerializer(serializers.ModelSerializer):
    """스터디 기록에 연결된 측정 구간 요약 (읽기 전용)."""

    class Meta:
        model = StudySession
        fields = ('id', 'started_at', 'ended_at', 'focus_sec')
        read_only_fields = fields


class PostSerializer(serializers.ModelSerializer):
    # 작성자는 항상 Token 사용자 (IntruderImage.perform_create). 응답에는 예전처럼 id 를 보여 주고 입력은 무시
    author = serializers.PrimaryKeyRelatedField(read_only=True)
    author_name = serializers.CharField(source='author.username', read_only=True)
    # 연결된 측정 구간 (웹 작성 화면에서 고름) — 읽기 전용이라 예전 POST · PATCH 는 그대로
    sessions = LinkedSessionSerializer(many=True, read_only=True)
    sessions_focus_sec = serializers.SerializerMethodField()
    study_date = serializers.DateField(read_only=True)

    class Meta:
        model = Post
        fields = ('id', 'author', 'author_name', 'title', 'text', 'created_date', 'published_date', 'image',
                  'study_date', 'sessions', 'sessions_focus_sec')

    def get_sessions_focus_sec(self, post):
        return round(sum(s.focus_sec for s in post.sessions.all()), 1)