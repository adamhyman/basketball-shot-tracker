import re

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import models, transaction
from django.utils import timezone

from sync.models import SyncedModel, next_version


def normalize_email(value):
    """Lowercased email, or None when blank. Raises ValidationError if it isn't an email."""
    value = (value or '').strip().lower()
    if not value:
        return None
    validate_email(value)
    return value


def normalize_phone(value):
    """Digits with a leading +country code, or None when blank.
    Numbers without a country code are treated as US numbers."""
    value = (value or '').strip()
    digits = re.sub(r'\D', '', value)
    if not digits:
        return None
    if value.startswith('+'):
        phone = '+' + digits
    elif len(digits) == 10:
        phone = '+1' + digits
    elif len(digits) == 11 and digits.startswith('1'):
        phone = '+' + digits
    else:
        raise ValidationError('Enter a phone number with its area code.')
    if not 8 <= len(phone) <= 16:
        raise ValidationError('Enter a valid phone number.')
    return phone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email=None, password=None, **fields):
        user = self.model(email=normalize_email(email), **fields)
        # Without a password the user can't log in until they claim the account.
        user.set_password(password)
        user.save()
        return user

    def create_superuser(self, email, password, **fields):
        return self.create_user(email, password, is_staff=True, is_superuser=True, **fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Type(models.TextChoices):
        PLAYER = 'player', 'Player'
        COACH = 'coach', 'Coach'
        YOUTH = 'youth', 'Youth'
        PARENT = 'parent', 'Parent'

    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    # Either one can be used to log in, so each must be unique when set.
    email = models.EmailField(unique=True, null=True, blank=True)
    phone = models.CharField(max_length=16, unique=True, null=True, blank=True)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.PLAYER)
    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)
    # Youth only: their parent's contact, entered by the coach or parent who manages them.
    # Setting either one invites that parent to link their own account to the youth.
    parent_email = models.EmailField(null=True, blank=True)
    parent_phone = models.CharField(max_length=16, null=True, blank=True)
    # Required for youth, and set by their coach or parent. At 14 a youth may switch to an adult account.
    birth_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    version = models.BigIntegerField(default=0, db_index=True)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    EMAIL_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    def __str__(self):
        return self.full_name or self.email or self.phone or self.id

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'.strip()

    @property
    def age(self):
        """Whole years old today, or None without a date of birth."""
        if self.birth_date is None:
            return None
        today = timezone.localdate()
        had_birthday = (today.month, today.day) >= (self.birth_date.month, self.birth_date.day)
        return today.year - self.birth_date.year - (0 if had_birthday else 1)

    @property
    def claimed(self):
        """False for users added by a coach or parent who haven't set a password yet."""
        return self.has_usable_password()

    def save(self, *args, **kwargs):
        # Every change goes out to the phones that can see this user.
        with transaction.atomic():
            self.version = next_version()
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = {*kwargs['update_fields'], 'version'}
            super().save(*args, **kwargs)

    def to_json(self, full=True):
        data = {
            'id': self.id,
            'firstName': self.first_name,
            'lastName': self.last_name,
            'type': self.type,
        }
        if full:
            data |= {
                'email': self.email,
                'phone': self.phone,
                'emailVerified': self.email_verified,
                'phoneVerified': self.phone_verified,
                'claimed': self.claimed,
            }
            if self.type == User.Type.YOUTH:
                data |= {
                    'parentEmail': self.parent_email,
                    'parentPhone': self.parent_phone,
                    'birthDate': self.birth_date.isoformat() if self.birth_date else None,
                }
            data |= {
                'updatedAt': round(self.updated_at.timestamp() * 1000),
            }
        return data


class Link(SyncedModel):
    """A coach or parent (manager) who can see and record for another user (member)."""

    class Role(models.TextChoices):
        COACH = 'coach', 'Coach'
        PARENT = 'parent', 'Parent'

    manager = models.ForeignKey(User, on_delete=models.CASCADE, related_name='member_links')
    member = models.ForeignKey(User, on_delete=models.CASCADE, related_name='manager_links')
    role = models.CharField(max_length=10, choices=Role.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['manager', 'member'], condition=models.Q(deleted=False), name='unique_active_link'
            ),
        ]

    def __str__(self):
        return f'{self.manager} → {self.member} ({self.role})'

    def to_json(self):
        return {
            'id': self.id,
            'managerId': self.manager_id,
            'memberId': self.member_id,
            'role': self.role,
            'updatedAt': round(self.updated_at.timestamp() * 1000),
            'deleted': self.deleted,
        }


class VerificationCode(models.Model):
    class Purpose(models.TextChoices):
        VERIFY_EMAIL = 'verify_email'
        CLAIM = 'claim'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    # The address the code went to, so changing the email makes the code useless.
    email = models.EmailField()
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)


class LoginLink(models.Model):
    """A one-time link a parent sends their child (by email or iMessage) to log the child in on a device.
    Only a hash of the token is stored, so the database alone can't be used to log anyone in."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f'Login link for {self.user}'


class ParentInvite(models.Model):
    """An invite for a youth's parent to link their own account to the youth. It goes to the parent
    email or phone that the youth's coach or parent entered. Only a hash of the token is stored."""

    youth = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    invited_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    # Exactly one is set: where the invite went. It only works while the youth still lists that address.
    email = models.EmailField(null=True, blank=True)
    phone = models.CharField(max_length=16, null=True, blank=True)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f'Invite to {self.email or self.phone} for {self.youth}'
