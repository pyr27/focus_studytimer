from blog.models import Post
from django.utils import timezone
from rest_framework import serializers

from study.models import StudySession

from . import records

DEFAULT_IMAGE = Post._meta.get_field('image').default


class LinkedSessionSerializer(serializers.ModelSerializer):
    """스터디 기록에 연결된 측정 구간 요약 (읽기 전용)."""

    class Meta:
        model = StudySession
        fields = ('id', 'started_at', 'ended_at', 'focus_sec')
        read_only_fields = fields


class SessionIdsField(serializers.Field):
    """연결할 측정 세션 id 목록 (앱 작성 · 수정 화면).
    JSON: [12, 13] · multipart: session_ids=12&session_ids=13 또는 '12,13' (웹 묶음 값과 같은 형식).
    빈 값('' · [])은 연결 해제. 보내지 않으면 그대로 (예전 요청 형식)."""

    def get_value(self, dictionary):
        if self.field_name not in dictionary:
            return serializers.empty
        if hasattr(dictionary, 'getlist'):     # multipart · form: 같은 이름 여러 번
            return dictionary.getlist(self.field_name)
        return dictionary.get(self.field_name)

    def to_internal_value(self, data):
        if data is None:
            return set()
        parts = data if isinstance(data, (list, tuple)) else [data]
        ids = set()
        for part in parts:
            if isinstance(part, bool):
                raise serializers.ValidationError('측정 구간 값이 올바르지 않아요.')
            if isinstance(part, int):
                ids.add(part)
                continue
            for raw in str(part).split(','):
                raw = raw.strip()
                if not raw:
                    continue
                if not raw.isdigit():
                    raise serializers.ValidationError('측정 구간 값이 올바르지 않아요.')
                ids.add(int(raw))
        return ids

    def to_representation(self, value):
        return sorted(value)


class PostSerializer(serializers.ModelSerializer):
    # 작성자는 항상 Token 사용자 (IntruderImage.perform_create). 응답에는 예전처럼 id 를 보여 주고 입력은 무시
    author = serializers.PrimaryKeyRelatedField(read_only=True)
    author_name = serializers.CharField(source='author.username', read_only=True)
    # 연결된 측정 구간 — 응답용. 'sessions' 로 보내도 무시 (예전 동작), 연결은 session_ids 로
    sessions = LinkedSessionSerializer(many=True, read_only=True)
    sessions_focus_sec = serializers.SerializerMethodField()
    session_groups = serializers.SerializerMethodField()
    # 선택 항목 — 보내지 않으면 예전 요청 형식 그대로 (Edge 게시 · 예전 앱)
    study_date = serializers.DateField(required=False, allow_null=True)
    session_ids = SessionIdsField(required=False, write_only=True)
    remove_image = serializers.BooleanField(required=False, write_only=True, default=False)

    class Meta:
        model = Post
        fields = ('id', 'author', 'author_name', 'title', 'text', 'created_date', 'published_date', 'image',
                  'study_date', 'sessions', 'sessions_focus_sec', 'session_groups', 'session_ids', 'remove_image')
        extra_kwargs = {'title': {'error_messages': {'blank': '제목을 입력해 주세요.', 'required': '제목을 입력해 주세요.',
                                                     'max_length': '제목은 200자 이하로 써 주세요.'}},
                        'text': {'allow_blank': True, 'required': False}}   # 앱: 내용은 비워도 저장 (제목만 필수)

    def get_sessions_focus_sec(self, post):
        return round(sum(s.focus_sec for s in post.sessions.all()), 1)

    def get_session_groups(self, post):
        """연결된 세션을 웹과 같은 규칙(10분 이하 간격)으로 묶은 것 — 앱 상세 · 수정 화면."""
        return [{k: g[k] for k in ('ids', 'start', 'end', 'focus_sec', 'distracted_sec', 'count', 'label')}
                for g in records.group_sessions(post.sessions.all())]

    def validate(self, attrs):
        ids = attrs.get('session_ids')
        if not ids:
            return attrs
        user = self.context['request'].user
        mine = list(StudySession.objects.filter(pk__in=ids, user=user))
        if len(mine) != len(ids):   # 없는 id · 다른 사람 세션 → 거부 (어느 쪽인지 알려 주지 않음, 웹 폼과 같은 문구)
            raise serializers.ValidationError({'session_ids': '본인의 측정 구간만 연결할 수 있어요.'})
        day = attrs.get('study_date') or (self.instance and self.instance.study_date) or timezone.localdate()
        if any(timezone.localdate(s.started_at) != day for s in mine):
            raise serializers.ValidationError({'session_ids': '고른 날짜의 측정 구간만 연결할 수 있어요.'})
        attrs['_study_day'] = day
        return attrs

    def _save(self, post_fn, validated_data):
        ids = validated_data.pop('session_ids', None)
        day = validated_data.pop('_study_day', None)
        remove = validated_data.pop('remove_image', False)
        if day and not validated_data.get('study_date'):
            validated_data['study_date'] = day          # 세션을 연결했으면 공부 날짜도 남긴다
        if remove and 'image' not in validated_data:
            validated_data['image'] = DEFAULT_IMAGE     # 사진 지우기 → 사진 없는 글과 같은 기본값
        post = post_fn(validated_data)
        if ids is not None:
            post.sessions.set(ids)
        return post

    def create(self, validated_data):
        return self._save(super().create, validated_data)

    def update(self, instance, validated_data):
        return self._save(lambda data: super(PostSerializer, self).update(instance, data), validated_data)
