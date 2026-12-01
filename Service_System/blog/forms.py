from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from .models import Post, Profile
from .phone import normalize_phone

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
