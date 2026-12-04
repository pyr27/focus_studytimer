from datetime import date as date_cls

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import FocusEvent, StudyNote, StudySession
from .models import MeasureState
from .serializers import (ControlSerializer, FocusEventSerializer, StatusReportSerializer, StudyNoteSerializer,
                          StudySessionSerializer)
from . import goals
from .ranking import PERIODS, ranking
from .stats import (cached_stats, daily_summary, grass_summary, live_status, monthly_summary, parse_month, parse_weeks,
                    set_enabled)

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

    def create(self, request, *args, **kwargs):
        """Edge 오프라인 큐(E4)가 응답을 못 받고 다시 보낸 경우: 같은 (session_uuid, type, at) 면 기존 1건을 200 으로."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        if d.get('session_uuid'):
            found = FocusEvent.objects.filter(user=request.user, session_uuid=d['session_uuid'], type=d['type'],
                                              at=d['at']).first()
            if found is not None:
                return Response(self.get_serializer(found).data, status=status.HTTP_200_OK)
        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def perform_create(self, serializer):
        uuid = serializer.validated_data.get('session_uuid')
        session = StudySession.objects.filter(user=self.request.user, client_uuid=uuid).first() if uuid else None
        serializer.save(user=self.request.user, session=session)


class StudyNoteViewSet(viewsets.ModelViewSet):
    """공부 기록 CRUD (S5). Token 필수 (세션 로그인 불가), 본인 것만 (타인 것은 404).
    ?date=YYYY-MM-DD → 그날 기록 (0 또는 1건), ?month=YYYY-MM → 그달 기록."""

    serializer_class = StudyNoteSerializer
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = StudyNote.objects.filter(user=self.request.user)
        params = self.request.query_params
        if 'date' in params:
            qs = qs.filter(date=parse_date(self.request))
        if params.get('month'):
            try:
                first = parse_month(params['month'])
            except ValueError:
                raise ValidationError({'month': 'YYYY-MM 형식이어야 합니다.'})
            qs = qs.filter(date__year=first.year, date__month=first.month)
        return qs

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def perform_destroy(self, instance):
        if instance.image:
            instance.image.delete(save=False)
        instance.delete()


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def daily_stats(request):
    """하루(서버 시간대, 세션 시작 시각 기준) 합계와 집중도 = focus_sec / present_sec. 60초 캐시 (X-Cache 헤더)."""
    day = parse_date(request)
    data, hit = cached_stats(request.user, f'daily:{day.isoformat()}', lambda: daily_summary(request.user, day))
    return Response(data, headers={'X-Cache': hit})


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def monthly_stats(request):
    """?month=YYYY-MM (생략 시 이번 달) 날짜별 focus_sec 등. 60초 캐시, 세션 생성 시 그 사용자 캐시 무효화."""
    raw = request.query_params.get('month')
    try:
        first = parse_month(raw) if raw else timezone.localdate().replace(day=1)
    except ValueError:
        raise ValidationError({'month': 'YYYY-MM 형식이어야 합니다.'})
    data, hit = cached_stats(request.user, f'monthly:{first:%Y-%m}', lambda: monthly_summary(request.user, first))
    return Response(data, headers={'X-Cache': hit})


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def grass_stats(request):
    """?weeks=N (기본 26, 1~53) 스터디 잔디 — 최근 N주 날짜별 focus_sec. 본인 것만, 60초 캐시 (X-Cache),
    세션 생성 · 수정 · 삭제 시 그 사용자 캐시 무효화 (일 · 월 집계와 같은 세대 번호). 키에 오늘 날짜 → 자정이 지나면 새로 계산."""
    try:
        weeks = parse_weeks(request.query_params.get('weeks'))
    except ValueError:
        raise ValidationError({'weeks': '1~53 사이의 정수여야 합니다.'})
    today = timezone.localdate()
    data, hit = cached_stats(request.user, f'grass:{weeks}:{today.isoformat()}',
                             lambda: grass_summary(request.user, weeks, today))
    return Response(data, headers={'X-Cache': hit})


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def ranking_view(request):
    """?period=day|week (기본 day) — 나 + 수락된 친구만, 표시 이름 · 순공 초 · 순위. 60초 캐시 (X-Cache)."""
    period = request.query_params.get('period', 'day')
    if period not in PERIODS:
        raise ValidationError({'period': 'day 또는 week 이어야 합니다.'})
    data, hit = ranking(request.user, period)
    return Response(data, headers={'X-Cache': hit})


@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def goal_view(request):
    """일일 목표 (#20). GET → 오늘 진행 {date, goal_sec, focus_sec, rate, achieved} + streak.
    PUT {daily_focus_sec: 초 | null} → 오늘부터 적용 (null · 0 = 목표 해제). 본인 것만."""
    if request.method == 'PUT':
        raw = request.data.get('daily_focus_sec')
        try:
            value = 0 if raw in (None, '') else int(float(raw))
            goals.set_goal(request.user, value)
        except (TypeError, ValueError) as e:
            msg = str(e) if '목표는' in str(e) else '숫자(초)로 보내 주세요.'
            raise ValidationError({'daily_focus_sec': [msg]})
    data = goals.progress(request.user)
    data['streak'] = goals.current_streak(request.user)
    return Response(data)


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def badges_view(request):
    """뱃지 (#20) — 서버가 조건 판정 (첫 측정 · 3일 연속 목표 달성 · 누적 10시간). 본인 것만."""
    return Response(goals.badges(request.user))


@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def control(request):
    """측정 제어값 {enabled}. 앱 · 웹이 PUT(측정 시작/종료), Edge 가 5초마다 GET. 본인 값만."""
    if request.method == 'PUT':
        ser = ControlSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        m = set_enabled(request.user, ser.validated_data['enabled'])
    else:
        m = MeasureState.for_user(request.user)
    return Response(ControlSerializer(m).data)


@api_view(['GET', 'PUT'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def status_view(request):
    """PUT: Edge 의 5초 보고 (상태 · 진행 중 세션 누적). GET: 앱 · 웹이 보는 실시간 상태 (15초 무보고 → OFFLINE)."""
    if request.method == 'PUT':
        m = MeasureState.for_user(request.user)
        ser = StatusReportSerializer(m, data=request.data)
        ser.is_valid(raise_exception=True)
        if ser.validated_data['state'] == MeasureState.IDLE or not ser.validated_data.get('measuring', True):
            # 세션 밖이면 누적값은 의미 없음
            ser.validated_data.update(session_started_at=None, present_sec=0, distracted_sec=0, focus_sec=0)
        ser.validated_data.setdefault('hint', '')  # 안내를 보내지 않는 Edge(예전 버전 · detect.py)면 지운다
        ser.save(reported_at=timezone.now())
    return Response(live_status(request.user))
