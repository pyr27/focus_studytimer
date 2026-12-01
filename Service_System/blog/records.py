"""스터디 기록 ↔ 측정 구간 (세션) 연결.

Edge 는 30초 넘게 자리를 비우면 세션을 나누므로 짧은 세션이 여럿 생길 수 있다 →
사이 간격이 GROUP_GAP(10분) 이하인 세션은 한 묶음으로 보여 주고 묶음 단위로 고르게 한다.
세션 날짜는 일 집계와 같은 규칙 (서버 시간대, 시작 시각 기준).
"""
from datetime import timedelta

from django.utils import timezone

from study.models import StudySession
from study.templatetags.study_extras import duration

GROUP_GAP = timedelta(minutes=10)


def day_sessions(user, day):
    """그날 시작한 본인 세션 (시간순)."""
    return list(StudySession.objects.filter(user=user, started_at__date=day).order_by('started_at'))


def hm(dt):
    return timezone.localtime(dt).strftime('%H:%M')


def group_sessions(sessions, gap=GROUP_GAP):
    """시간순 세션 → 묶음 [{'ids', 'start', 'end', 'focus_sec', 'distracted_sec', 'count', 'label', 'key'}]."""
    groups = []
    for s in sorted(sessions, key=lambda x: x.started_at):
        if groups and s.started_at - groups[-1]['_end'] <= gap:
            g = groups[-1]
            g['_end'] = max(g['_end'], s.ended_at)
            g['ids'].append(s.pk)
            g['focus_sec'] += s.focus_sec
            g['distracted_sec'] += s.distracted_sec
        else:
            groups.append({'_start': s.started_at, '_end': s.ended_at, 'ids': [s.pk],
                           'focus_sec': s.focus_sec, 'distracted_sec': s.distracted_sec})
    for g in groups:
        g['start'], g['end'] = hm(g.pop('_start')), hm(g.pop('_end'))
        g['count'] = len(g['ids'])
        g['key'] = ','.join(str(i) for i in g['ids'])
        g['label'] = segment_label(g)
    return groups


def segment_label(g):
    """'16:02 ~ 17:58 · 순공 1시간 52분 · 딴짓 4분' (딴짓 1분 미만이면 생략)."""
    text = f"{g['start']} ~ {g['end']} · 순공 {duration(g['focus_sec'])}"
    if g['distracted_sec'] >= 60:
        text += f" · 딴짓 {duration(g['distracted_sec'])}"
    return text


def summary(sessions):
    """연결된 세션 요약 — 목록 · 상세 · API 공용. 없으면 None.
    {'start', 'end', 'focus_sec', 'groups'} — start ~ end 는 첫 세션 시작 ~ 마지막 세션 끝."""
    sessions = sorted(sessions, key=lambda x: x.started_at)
    if not sessions:
        return None
    return {'start': hm(sessions[0].started_at), 'end': hm(max(s.ended_at for s in sessions)),
            'focus_sec': sum(s.focus_sec for s in sessions), 'groups': group_sessions(sessions)}
