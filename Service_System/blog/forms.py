from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from .models import Post

class PhotoInput(forms.ClearableFileInput):
    """사진 입력 — 동작은 ClearableFileInput 그대로, 화면 문구만 한국어 (Currently / Change / Clear)."""
    initial_text = '지금 사진'
    input_text = '바꾸기'
    clear_checkbox_label = '사진 지우기'


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ('title', 'text', 'image',)
        labels = {'title': '제목', 'text': '내용', 'image': '사진'}
        widgets = {
            'text': forms.Textarea(attrs={'rows': 8, 'placeholder': '오늘 공부한 내용, 느낀 점, 내일 할 일을 적어 보세요'}),
            'image': PhotoInput(attrs={'accept': 'image/*'}),
        }


class LoginForm(AuthenticationForm):
    """로그인 — 동작은 AuthenticationForm 그대로, 입력 이름만 '아이디' · '비밀번호'."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('label_suffix', '')  # '아이디:' → '아이디'
        super().__init__(*args, **kwargs)
        self.fields['username'].label = '아이디'
        self.fields['password'].label = '비밀번호'


class SignupForm(UserCreationForm):
    phone = forms.RegexField(
        label="전화번호",
        regex=r'^[0-9\-]{9,13}$',
        error_messages={'invalid': "숫자와 '-'만 입력해주세요. (예: 010-1234-5678)"},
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
