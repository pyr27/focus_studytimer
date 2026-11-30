from django.contrib import admin

from .models import FocusEvent, MeasureState, StudyNote, StudySession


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
