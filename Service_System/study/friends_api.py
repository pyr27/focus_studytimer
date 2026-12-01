"""/api/friends/… — 앱 친구 화면 (study/friends.py 규칙). Token(앱) 또는 세션(웹) 인증, 본인 관계만."""
from django.urls import reverse
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import friends
from .views import AUTH


def error(e):
    res = Response({'detail': e.message, 'code': e.code}, status=e.status)
    if e.retry_after:
        res['Retry-After'] = str(e.retry_after)
    return res


def invite_json(request, invite):
    return {'token': invite.token, 'url': request.build_absolute_uri(reverse('friend-invite', args=[invite.token])),
            'expires_at': invite.expires_at}


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def overview(request):
    """GET /api/friends/ → {my_phone, friends, received, sent, searches_left}"""
    data = friends.overview(request.user)
    data['searches_left'] = friends.searches_left(request.user)
    return Response(data)


@api_view(['PUT'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def my_phone(request):
    """PUT /api/friends/phone/ {phone} → 내 번호 등록 · 변경 (본인에게만 응답)"""
    try:
        return Response({'my_phone': friends.set_my_phone(request.user, request.data.get('phone', ''))})
    except friends.FriendError as e:
        return error(e)


@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def search(request):
    """POST /api/friends/search/ {phone} → {found, display_name?, relation?, target?, searches_left}"""
    try:
        return Response(friends.search_by_phone(request.user, request.data.get('phone', '')))
    except friends.FriendError as e:
        return error(e)


@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def send_request(request):
    """POST /api/friends/requests/ {target} → 201 {id, status, display_name}"""
    try:
        f = friends.send_request(request.user, request.data.get('target', ''))
    except friends.FriendError as e:
        return error(e)
    return Response({'id': f.pk, 'status': f.status, 'display_name': friends.display_name(f.other(request.user))},
                    status=status.HTTP_201_CREATED)


@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def respond(request, pk, action):
    """POST /api/friends/requests/{id}/accept/ · /reject/ (받은 사람만)"""
    if action not in ('accept', 'reject'):
        return Response({'detail': '없는 동작이에요.'}, status=status.HTTP_404_NOT_FOUND)
    try:
        if action == 'accept':
            f = friends.accept(request.user, pk)
            return Response({'id': f.pk, 'status': f.status, 'display_name': friends.display_name(f.other(request.user))})
        friends.reject(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
    except friends.FriendError as e:
        return error(e)


@api_view(['DELETE'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def remove(request, pk):
    """DELETE /api/friends/{id}/ → 친구 삭제 · 보낸 요청 취소"""
    try:
        friends.remove(request.user, pk)
    except friends.FriendError as e:
        return error(e)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def create_invite(request):
    """POST /api/friends/invites/ → 201 {token, url, expires_at}"""
    return Response(invite_json(request, friends.create_invite(request.user)), status=status.HTTP_201_CREATED)


@api_view(['GET'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def invite_detail(request, token):
    """GET /api/friends/invites/{token}/ → {inviter, expires_at} (만료 · 사용됨이면 410)"""
    try:
        invite = friends.get_invite(token)
    except friends.FriendError as e:
        return error(e)
    return Response({'inviter': friends.display_name(invite.inviter), 'expires_at': invite.expires_at,
                     'mine': invite.inviter_id == request.user.pk})


@api_view(['POST'])
@authentication_classes(AUTH)
@permission_classes([IsAuthenticated])
def accept_invite(request, token):
    """POST /api/friends/invites/{token}/accept/ → {id, status, display_name}"""
    try:
        f = friends.accept_invite(request.user, token)
    except friends.FriendError as e:
        return error(e)
    return Response({'id': f.pk, 'status': f.status, 'display_name': friends.display_name(f.other(request.user))})
