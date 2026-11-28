from datetime import date as date_cls

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import FocusEvent, StudySession
from .serializers import FocusEventSerializer, StudySessionSerializer

# Token 이 첫 번째여야 비인증 응답이 403 이 아닌 401 (WWW-Authenticate: Token)
AUTH = [TokenAuthentication, SessionAuthentication]


def parse_date(request):
    """?date=YYYY-MM-DD (없으면 서버 시간대 기준 오늘)."""
    raw = request.query_params.get('date')
    if not raw:
        return timezone.localdate()
    try:
        return date_cls.fromisoformat(raw)
    except ValueError:
        raise ValidationError({'date': 'YYYY-MM-DD 형식이어야 합니다.'})


class OwnedViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                   viewsets.GenericViewSet):
    """본인 것만 조회 (타인 것은 404). user 는 요청 사용자로 지정."""

    authentication_classes = AUTH
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = self.queryset.filter(user=self.request.user)
        if 'date' in self.request.query_params:
            qs = qs.filter(**{f'{self.date_field}__date': parse_date(self.request)})
        return qs


class StudySessionViewSet(OwnedViewSet):
    queryset = StudySession.objects.all()
    serializer_class = StudySessionSerializer
    date_field = 'started_at'

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        uuid = serializer.validated_data['client_uuid']
        existing = self._existing(uuid)
        if existing is not None:
            return existing
        try:
            with transaction.atomic():
                session = serializer.save(user=request.user)
        except IntegrityError:  # 동시에 같은 client_uuid 가 들어온 경우
            existing = self._existing(uuid)
            if existing is not None:
                return existing
            raise
        # 세션보다 먼저 올라온 이벤트 연결
        FocusEvent.objects.filter(user=request.user, session_uuid=uuid, session__isnull=True).update(session=session)
        return Response(self.get_serializer(session).data, status=status.HTTP_201_CREATED)

    def _existing(self, uuid):
        """같은 사용자의 같은 client_uuid 면 기존 1건을 200 으로, 다른 사용자가 쓴 값이면 400."""
        found = StudySession.objects.filter(client_uuid=uuid).first()
        if found is None:
            return None
        if found.user_id != self.request.user.id:
            raise ValidationError({'client_uuid': '이미 사용된 값입니다.'})
        return Response(self.get_serializer(found).data, status=status.HTTP_200_OK)


class FocusEventViewSet(OwnedViewSet):
    queryset = FocusEvent.objects.all()
    serializer_class = FocusEventSerializer
    date_field = 'at'

    def perform_create(self, serializer):
        uuid = serializer.validated_data.get('session_uuid')
        session = StudySession.objects.filter(user=self.request.user, client_uuid=uuid).first() if uuid else None
        serializer.save(user=self.request.user, session=session)


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def daily_stats(request):
    """하루(서버 시간대, 세션 시작 시각 기준) 합계와 집중도 = focus_sec / present_sec."""
    day = parse_date(request)
    agg = StudySession.objects.filter(user=request.user, started_at__date=day).aggregate(
        present_sec=Sum('present_sec'), distracted_sec=Sum('distracted_sec'), focus_sec=Sum('focus_sec'),
        sessions=Count('id'))
    present = round(agg['present_sec'] or 0.0, 3)
    focus = round(agg['focus_sec'] or 0.0, 3)
    return Response({
        'date': day.isoformat(),
        'present_sec': present,
        'distracted_sec': round(agg['distracted_sec'] or 0.0, 3),
        'focus_sec': focus,
        'sessions': agg['sessions'],
        'focus_rate': round(focus / present, 4) if present else 0.0,
    })
