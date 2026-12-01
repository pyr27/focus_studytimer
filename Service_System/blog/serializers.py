from blog.models import Post
from rest_framework import serializers

class PostSerializer(serializers.ModelSerializer):
    # 작성자는 항상 Token 사용자 (IntruderImage.perform_create). 응답에는 예전처럼 id 를 보여 주고 입력은 무시
    author = serializers.PrimaryKeyRelatedField(read_only=True)
    author_name = serializers.CharField(source='author.username', read_only=True)

    class Meta:
        model = Post
        fields = ('id', 'author', 'author_name', 'title', 'text', 'created_date', 'published_date', 'image')