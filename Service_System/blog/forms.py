from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.utils import timezone

from study.models import StudySession

from .models import Post, Profile
from .phone import normalize_phone

class PhotoInput(forms.ClearableFileInput):
    """사진 입력 — 동작은 ClearableFileInput 그대로, 화면 문구만 한국어 (Currently / Change / Clear)."""
    initial_text = '지금 사진'
    input_text = '바꾸기'
    clear_checkbox_label = '사진 지우기'


class SessionIdsField(forms.Field):
    """선택한 측정 묶음들 — 체크박스 값이 '12,13,14' (묶음 안의 세션 id) 이고 여러 개 올 수 있다 → id 집합."""
    widget = forms.MultipleHiddenInput

    def to_python(self, value):
        ids = set()
        for part in value or []:
            for raw in str(part).split(','):
                raw = raw.strip()
                if not raw:
                    continue
                if not raw.isdigit():
                    raise forms.ValidationError('측정 구간 값이 올바르지 않아요.', code='invalid')
                ids.add(int(raw))
        return ids


class PostForm(forms.ModelForm):
    """스터디 기록 작성 · 수정. user 를 받아 본인 세션만 연결할 수 있게 검사한다 (측정 구간은 선택 항목)."""
    sessions = SessionIdsField(required=False, label='측정 구간')

    class Meta:
        model = Post
        fields = ('study_date', 'title', 'text', 'image',)
        labels = {'study_date': '공부한 날짜', 'title': '제목', 'text': '내용', 'image': '사진'}
        widgets = {
            'study_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'text': forms.Textarea(attrs={'rows': 8, 'placeholder': '오늘 공부한 내용, 느낀 점, 내일 할 일을 적어 보세요'}),
            'image': PhotoInput(attrs={'accept': 'image/*'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields['study_date'].required = False
        if self.instance.pk:
            # 수정할 때는 사진을 다시 올리지 않아도 된다 (안 올리면 지금 사진 그대로)
            self.fields['image'].required = False
            if self.instance.image.name == Post._meta.get_field('image').default:
                self.initial['image'] = None   # 사진 없이 만든 글: '지금 사진: images/default_error.png' 를 보이지 않게
        if not self.is_bound and not self.initial.get('study_date'):
            self.initial['study_date'] = self.instance.study_date or timezone.localdate()

    def clean(self):
        data = super().clean()
        ids = data.get('sessions') or set()
        if not ids:
            return data
        day = data.get('study_date') or timezone.localdate()
        mine = StudySession.objects.filter(pk__in=ids, user=self.user)
        if mine.count() != len(ids):  # 없는 id · 다른 사람 세션 → 거부 (어느 쪽인지 알려 주지 않음)
            self.add_error('sessions', '본인의 측정 구간만 연결할 수 있어요.')
        elif any(timezone.localdate(s.started_at) != day for s in mine):
            self.add_error('sessions', '고른 날짜의 측정 구간만 연결할 수 있어요.')
        return data

    def save(self, commit=True):
        post = super().save(commit=commit)
        if commit:
            self.save_sessions(post)
        return post

    def save_sessions(self, post):
        post.sessions.set(self.cleaned_data.get('sessions') or [])


class LoginForm(AuthenticationForm):
    """로그인 — 동작은 AuthenticationForm 그대로, 입력 이름만 '아이디' · '비밀번호'."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('label_suffix', '')  # '아이디:' → '아이디'
        super().__init__(*args, **kwargs)
        self.fields['username'].label = '아이디'
        self.fields['password'].label = '비밀번호'


class SignupForm(UserCreationForm):
    phone = forms.CharField(
        label='전화번호', max_length=20,
        help_text='친구가 내 번호로 나를 찾을 때만 써요. 다른 사람에게는 보이지 않아요.',
        widget=forms.TextInput(attrs={'type': 'tel', 'autocomplete': 'tel', 'placeholder': '010-1234-5678'}),
        error_messages={'required': '전화번호를 입력해 주세요.'},
    )

    class Meta(UserCreationForm.Meta):
        fields = ('username',)

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('label_suffix', '')  # '아이디:' → '아이디'
        super().__init__(*args, **kwargs)
        self.fields['username'].label = '아이디'
        self.fields['username'].help_text = '150자 이하 · 영문, 숫자, @ . + - _ 만 쓸 수 있어요.'
        self.fields['password1'].label = '비밀번호'
        self.fields['password2'].label = '비밀번호 확인'
        self.fields['password2'].help_text = '확인을 위해 같은 비밀번호를 한 번 더 입력하세요.'

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data['phone'])
        if Profile.objects.filter(phone=phone).exists():
            raise forms.ValidationError('이미 가입된 전화번호예요. 내 계정이라면 로그인해 주세요.', code='duplicate')
        return phone
