from django import template

register = template.Library()


@register.filter
def duration(sec):
    """초 → '1시간 5분' / '13분' / '40초'."""
    s = max(0, round(float(sec or 0)))
    h, m = s // 3600, s % 3600 // 60
    if h and m:
        return f'{h}시간 {m}분'
    if h:
        return f'{h}시간'
    if m:
        return f'{m}분'
    return f'{s}초'


@register.filter
def minutes(sec):
    """초 → '52분' (1분 미만은 '40초')."""
    s = max(0, round(float(sec or 0)))
    return f'{s}초' if s < 60 else f'{round(s / 60)}분'


@register.filter
def hours_part(sec):
    return int(float(sec or 0)) // 3600


@register.filter
def minutes_part(sec):
    return int(float(sec or 0)) % 3600 // 60
