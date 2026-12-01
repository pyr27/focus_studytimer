from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import Post

class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ('title', 'text', 'image',)
        labels = {'title': '제목', 'text': '내용', 'image': '사진'}
        widgets = {
            'text': forms.Textarea(attrs={'rows': 8, 'placeholder': '오늘 공부한 내용, 느낀 점, 내일 할 일을 적어 보세요'}),
            'image': forms.ClearableFileInput(attrs={'accept': 'image/*'}),
        }


class SignupForm(UserCreationForm):
    phone = forms.RegexField(
        label="전화번호",
        regex=r'^[0-9\-]{9,13}$',
        error_messages={'invalid': "숫자와 '-'만 입력해주세요. (예: 010-1234-5678)"},
    )

    class Meta(UserCreationForm.Meta):
        fields = ('username',)
