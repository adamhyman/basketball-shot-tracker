"""Six-digit codes sent by email, for verifying an address or claiming an account."""

import secrets
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.utils import timezone

from .models import VerificationCode

LIFETIME = timedelta(minutes=15)
RESEND_WAIT = timedelta(seconds=60)
MAX_ATTEMPTS = 5

MESSAGES = {
    VerificationCode.Purpose.VERIFY_EMAIL: ('Verify your email', 'Your Shot Tracker verification code is {code}.'),
    VerificationCode.Purpose.CLAIM: (
        'Claim your Shot Tracker account',
        'Someone added you to Shot Tracker. Use code {code} to set a password and claim your account.',
    ),
}


def send_code(user, purpose):
    """Email a new code to the user's address, replacing any earlier one.
    Returns False without sending if a code went out less than a minute ago."""
    now = timezone.now()
    codes = VerificationCode.objects.filter(user=user, purpose=purpose)
    if codes.filter(created_at__gt=now - RESEND_WAIT).exists():
        return False
    codes.delete()
    code = f'{secrets.randbelow(10**6):06d}'
    VerificationCode.objects.create(
        user=user, purpose=purpose, email=user.email, code_hash=make_password(code), expires_at=now + LIFETIME
    )
    subject, body = MESSAGES[purpose]
    send_mail(subject, body.format(code=code), None, [user.email])
    return True


def use_code(user, purpose, code):
    """True if the code is right. A right code works once; a code stops working after too many wrong tries."""
    entry = VerificationCode.objects.filter(
        user=user, purpose=purpose, email=user.email, expires_at__gt=timezone.now()
    ).first()
    if entry is None or entry.attempts >= MAX_ATTEMPTS:
        return False
    if not check_password(str(code or '').strip(), entry.code_hash):
        entry.attempts += 1
        entry.save(update_fields=['attempts'])
        return False
    entry.delete()
    return True
