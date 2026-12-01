from django.contrib import admin

from .models import FocusEvent, FriendInvite, Friendship, MeasureState, StudyNote, StudySession


@admin.register(StudySession)
class StudySessionAdmin(admin.ModelAdmin):
    list_display = ('user', 'started_at', 'ended_at', 'present_sec', 'distracted_sec', 'focus_sec')
    list_filter = ('user',)
    readonly_fields = ('focus_sec', 'client_uuid', 'created_at')


@admin.register(FocusEvent)
class FocusEventAdmin(admin.ModelAdmin):
    list_display = ('user', 'type', 'at', 'session')
    list_filter = ('user', 'type')


@admin.register(MeasureState)
class MeasureStateAdmin(admin.ModelAdmin):
    list_display = ('user', 'enabled', 'state', 'measuring', 'reported_at')


@admin.register(StudyNote)
class StudyNoteAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'content', 'tags', 'updated_at')
    list_filter = ('user',)


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ('requester', 'recipient', 'status', 'via_invite', 'created_at', 'accepted_at')
    list_filter = ('status', 'via_invite')


@admin.register(FriendInvite)
class FriendInviteAdmin(admin.ModelAdmin):
    """초대 token 은 링크 그 자체(비밀값)라 목록 · 수정 화면에 보이지 않게 한다."""
    list_display = ('inviter', 'created_at', 'expires_at', 'used_by', 'used_at')
    exclude = ('token',)
    readonly_fields = ('inviter', 'expires_at', 'used_by', 'used_at')
