from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import ValidationError

from .models import User, normalize_email, normalize_phone

TEST_ACCOUNT_EMAIL = 'q'
# The test accounts from seed_test_users have emails here. .test is reserved, so no real address can have it.
TEST_EMAIL_DOMAIN = 'shottracker.test'
# The test accounts' login code, which works without being sent.
TEST_LOGIN_CODE = '000000'


def is_test_account(user):
    """While developing, "q" and the seed_test_users accounts log in with TEST_LOGIN_CODE. Never on the real
    server, where DEBUG is off."""
    email = user.email or ''
    return settings.DEBUG and (email == TEST_ACCOUNT_EMAIL or email.endswith('@' + TEST_EMAIL_DOMAIN))


def find_user(identifier):
    """The user with this email or phone number, or None."""
    identifier = (identifier or '').strip()
    # While developing, the test account from ensure_test_user logs in to the admin as just "q".
    if settings.DEBUG and identifier.lower() == TEST_ACCOUNT_EMAIL:
        return User.objects.filter(email=TEST_ACCOUNT_EMAIL).first()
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
