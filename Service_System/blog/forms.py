from django import forms
from django.contrib.auth.forms import UserCreationForm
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


class SignupForm(UserCreationForm):
    phone = forms.RegexField(
        label="전화번호",
        regex=r'^[0-9\-]{9,13}$',
        error_messages={'invalid': "숫자와 '-'만 입력해주세요. (예: 010-1234-5678)"},
    )

    class Meta(UserCreationForm.Meta):
        fields = ('username',)
