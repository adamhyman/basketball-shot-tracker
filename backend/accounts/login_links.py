"""One-time login links that a parent sends to their child."""

import hashlib
import secrets
from datetime import timedelta

from django.utils import timezone

from .models import LoginLink

LIFETIME = timedelta(days=7)


def hash_token(token):
    # The token is 32 random bytes, so a fast hash is enough; it also lets us look the link up by hash.
    return hashlib.sha256(token.encode()).hexdigest()


def create_link(user, created_by):
    """A new token for the user, replacing any earlier link so only the latest one works.
    Returns (token, expires_at)."""
    LoginLink.objects.filter(user=user).delete()
    token = secrets.token_urlsafe(32)
    expires_at = timezone.now() + LIFETIME
    LoginLink.objects.create(user=user, created_by=created_by, token_hash=hash_token(token), expires_at=expires_at)
    return token, expires_at


def use_link(token):
    """The user the token logs in, or None. A link works once."""
    if not isinstance(token, str) or not 0 < len(token) <= 100:
        return None
    link = LoginLink.objects.select_related('user').filter(token_hash=hash_token(token.strip())).first()
    if link is None:
        return None
    link.delete()
    if link.expires_at <= timezone.now() or not link.user.is_active:
        return None
    return link.user
