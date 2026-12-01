from django.contrib import admin

from .models import Post, Profile
from .phone import mask_phone

admin.site.register(Post)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    """전화번호는 본인 외에는 보여 주지 않는다 → 관리자 화면에서도 가린 값만, 수정 폼에 번호 칸 없음."""
    list_display = ('user', 'phone_masked')
    fields = ('user', 'phone_masked')
    readonly_fields = ('phone_masked',)
    search_fields = ('user__username',)

    @admin.display(description='전화번호')
    def phone_masked(self, obj):
        return mask_phone(obj.phone)
