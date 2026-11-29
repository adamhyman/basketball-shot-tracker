from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import ValidationError

from .models import User, normalize_email, normalize_phone


def find_user(identifier):
    """The user with this email or phone number, or None."""
    identifier = (identifier or '').strip()
    try:
        if '@' in identifier:
            return User.objects.filter(email=normalize_email(identifier)).first()
        phone = normalize_phone(identifier)
    except ValidationError:
        return None
    return User.objects.filter(phone=phone).first() if phone else None


class EmailOrPhoneBackend(ModelBackend):
    # `username` is what the admin login form sends.
    def authenticate(self, request, identifier=None, username=None, password=None, **kwargs):
        user = find_user(identifier or username)
        if user is None or password is None:
            # Hash anyway, so the response time doesn't reveal whether the account exists.
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
