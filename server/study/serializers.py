from rest_framework import serializers

from .models import FocusEvent, MeasureState, StudySession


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
        fields = ('state', 'measuring', 'session_started_at', 'present_sec', 'distracted_sec', 'focus_sec')
        extra_kwargs = {'state': {'required': True}}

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
