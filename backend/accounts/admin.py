from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from .models import Link, ParentInvite, User


class UserAddForm(UserCreationForm):
    class Meta:
        model = User
        fields = ['email', 'first_name', 'last_name', 'type']


class UserEditForm(UserChangeForm):
    class Meta:
        model = User
        fields = '__all__'


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = UserEditForm
    add_form = UserAddForm
    ordering = ['last_name', 'first_name']
    list_display = ['__str__', 'type', 'email', 'phone', 'claimed', 'created_by']
    list_filter = ['type', 'email_verified', 'phone_verified', 'is_staff']
    search_fields = ['first_name', 'last_name', 'email', 'phone']
    readonly_fields = ['id', 'created_by', 'date_joined', 'last_login', 'updated_at', 'version']
    fieldsets = [
        (None, {'fields': ['id', 'first_name', 'last_name', 'type', 'password']}),
        ('Contact', {'fields': ['email', 'email_verified', 'phone', 'phone_verified']}),
        ('Parent (youth only)', {'fields': ['parent_email', 'parent_phone']}),
        ('Permissions', {'fields': ['is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions']}),
        ('History', {'fields': ['created_by', 'date_joined', 'last_login', 'updated_at', 'version']}),
    ]
    add_fieldsets = [
        (None, {'fields': ['email', 'first_name', 'last_name', 'type', 'password1', 'password2']}),
    ]

    @admin.display(boolean=True)
    def claimed(self, obj):
        return obj.claimed


@admin.register(Link)
class LinkAdmin(admin.ModelAdmin):
    list_display = ['manager', 'member', 'role', 'deleted']
    list_filter = ['role', 'deleted']


@admin.register(ParentInvite)
class ParentInviteAdmin(admin.ModelAdmin):
    list_display = ['youth', 'email', 'phone', 'invited_by', 'created_at', 'expires_at']
    readonly_fields = ['token_hash']
