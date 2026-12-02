from rest_framework import serializers

from .models import FocusEvent, MeasureState, StudyNote, StudySession

MAX_TAGS = 10
MAX_TAG_LEN = 40
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5MB


class ControlSerializer(serializers.ModelSerializer):
    """GET/PUT /api/control/ : {enabled} (앱 · 웹의 측정 시작/종료)"""

    class Meta:
        model = MeasureState
        fields = ('enabled', 'enabled_changed_at')
        read_only_fields = ('enabled_changed_at',)
        extra_kwargs = {'enabled': {'required': True}}


class StatusReportSerializer(serializers.ModelSerializer):
    """PUT /api/status/ : Edge 의 5초 보고 (상태 + 진행 중 세션 누적 시간)"""

    class Meta:
        model = MeasureState
        fields = ('state', 'measuring', 'session_started_at', 'present_sec', 'distracted_sec', 'focus_sec', 'hint')
        extra_kwargs = {'state': {'required': True}, 'hint': {'required': False}}

    def validate(self, attrs):
        if attrs.get('distracted_sec', 0) > attrs.get('present_sec', 0):
            raise serializers.ValidationError({'distracted_sec': 'present_sec 보다 클 수 없습니다.'})
        return attrs


class StudySessionSerializer(serializers.ModelSerializer):
    """user 는 요청 사용자로 지정되고, focus_sec 은 present_sec - distracted_sec 로 서버가 계산한다 (본문 값 무시)."""

    focus_rate = serializers.SerializerMethodField()

    class Meta:
        model = StudySession
        fields = ('id', 'client_uuid', 'started_at', 'ended_at', 'present_sec', 'distracted_sec', 'focus_sec',
                  'focus_rate', 'created_at')
        read_only_fields = ('id', 'focus_sec', 'focus_rate', 'created_at')
        # 멱등 처리는 뷰에서 하므로 unique 검증기는 끈다 (중복이면 기존 건 반환)
        extra_kwargs = {'client_uuid': {'validators': []}}

    def get_focus_rate(self, obj):
        return round(obj.focus_sec / obj.present_sec, 4) if obj.present_sec else 0.0

    def validate(self, attrs):
        if attrs['ended_at'] < attrs['started_at']:
            raise serializers.ValidationError({'ended_at': 'started_at 이후여야 합니다.'})
        if attrs.get('distracted_sec', 0) > attrs['present_sec']:
            raise serializers.ValidationError({'distracted_sec': 'present_sec 보다 클 수 없습니다.'})
        return attrs


class FocusEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = FocusEvent
        fields = ('id', 'type', 'at', 'session', 'session_uuid', 'created_at')
        read_only_fields = ('id', 'session', 'created_at')


class StudyNoteSerializer(serializers.ModelSerializer):
    """공부 기록. user 는 요청 사용자. multipart(사진 포함) · JSON 모두 받는다.
    multipart 에서 tags 는 JSON 문자열('["Text", "Paper"]'), remove_image=true 면 사진 삭제."""

    remove_image = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = StudyNote
        fields = ('id', 'date', 'content', 'image', 'tags', 'remove_image', 'created_at', 'updated_at')
        read_only_fields = ('id', 'created_at', 'updated_at')
        # (user, date) 중복은 validate 에서 요청 사용자 기준으로 검사 (user 가 본문에 없으므로)
        validators = []

    def validate_tags(self, value):
        if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
            raise serializers.ValidationError('문자열 목록이어야 합니다.')
        cleaned = []
        for t in (t.strip() for t in value):
            if not t:
                continue
            if len(t) > MAX_TAG_LEN:
                raise serializers.ValidationError(f'태그는 {MAX_TAG_LEN}자 이하여야 합니다.')
            if t not in cleaned:
                cleaned.append(t)
        if len(cleaned) > MAX_TAGS:
            raise serializers.ValidationError(f'태그는 {MAX_TAGS}개까지입니다.')
        return cleaned

    def validate_image(self, value):
        if value and value.size > MAX_IMAGE_BYTES:
            raise serializers.ValidationError('사진은 5MB 이하여야 합니다.')
        return value

    def validate(self, attrs):
        user = self.context['request'].user
        day = attrs.get('date', getattr(self.instance, 'date', None))
        dup = StudyNote.objects.filter(user=user, date=day)
        if self.instance is not None:
            dup = dup.exclude(pk=self.instance.pk)
        if dup.exists():
            raise serializers.ValidationError({'date': '이 날짜의 기록이 이미 있습니다. 수정(PATCH)해 주세요.'})
        return attrs

    def create(self, validated_data):
        validated_data.pop('remove_image', None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        remove = validated_data.pop('remove_image', False)
        old = instance.image.name if instance.image else None
        if remove and 'image' not in validated_data:
            validated_data['image'] = None
        note = super().update(instance, validated_data)
        if old and (not note.image or note.image.name != old):
            instance.image.storage.delete(old)  # 바뀌었거나 지운 옛 사진 파일 정리
        return note
