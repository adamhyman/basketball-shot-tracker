"""Invites for a youth's parent to link their own account to the youth.

When a coach or parent enters a youth's parent email, the server emails the parent an invite.
There's no texting service, so for a parent phone the app asks for an invite link and sends it
from the coach's or parent's own phone. Either way, the parent opens the link, signs up or logs in,
and accepts, which links their account to the youth as a parent.
"""

import secrets
from datetime import timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from sync.models import next_version

from .login_links import hash_token
from .mail import send
from .models import Link, ParentInvite, SentEmail, User

LIFETIME = timedelta(days=30)
RESEND_WAIT = timedelta(seconds=60)


def create_invite(youth, invited_by, email=None, phone=None):
    """A new invite to this address, replacing earlier ones to it so only the latest works.
    Returns (token, expires_at), or None if one went to this address less than a minute ago."""
    now = timezone.now()
    earlier = ParentInvite.objects.filter(youth=youth, email=email, phone=phone)
    if earlier.filter(created_at__gt=now - RESEND_WAIT).exists():
        return None
    earlier.delete()
    token = secrets.token_urlsafe(32)
    expires_at = now + LIFETIME
    ParentInvite.objects.create(
        youth=youth, invited_by=invited_by, email=email, phone=phone,
        token_hash=hash_token(token), expires_at=expires_at,
    )
    return token, expires_at


def invite_url(request, token):
    return request.build_absolute_uri(reverse('parent-invite-page', args=[token]))


def name_of(user, fallback):
    return user.first_name or user.full_name or fallback


def invite_message(youth, invited_by, url, has_account):
    """(subject, body) for an invite. The body also works as a text message."""
    kid = name_of(youth, 'your child')
    by = invited_by.full_name or 'Someone'
    if has_account:
        ask = f"Open this link to connect your EveryGameHQ account to {kid}'s and follow their practice:"
    else:
        ask = f"Sign up for EveryGameHQ to see and manage {kid}'s account. Open this link to get started:"
    body = f"{by} added {kid} to EveryGameHQ and listed you as {kid}'s parent.\n\n{ask}\n{url}\n\nThe link expires in 30 days."
    return f'{by} added {kid} to EveryGameHQ', body


def has_account(email=None, phone=None):
    users = User.objects.exclude(type=User.Type.YOUTH)
    return users.filter(email=email).exists() if email else users.filter(phone=phone).exists()


def email_invite(request, youth, invited_by):
    """Emails an invite to the youth's parent email, once the current transaction commits.
    Returns False without sending if one went to that address less than a minute ago."""
    email = youth.parent_email
    created = create_invite(youth, invited_by, email=email)
    if created is None:
        return False
    subject, body = invite_message(youth, invited_by, invite_url(request, created[0]), has_account(email=email))
    # Sent after commit, so a sync that fails doesn't leave an email out for an invite that doesn't exist.
    transaction.on_commit(lambda: send(subject, body, email, SentEmail.Type.PARENT_INVITE, invited_by))
    return True


def find_invite(token):
    """The invite this token belongs to, or None if it's wrong, expired, or the youth's parent
    address has changed since it was sent."""
    if not isinstance(token, str) or not 0 < len(token) <= 100:
        return None
    invite = (
        ParentInvite.objects.select_related('youth', 'invited_by')
        .filter(token_hash=hash_token(token.strip()), expires_at__gt=timezone.now())
        .first()
    )
    if invite is None:
        return None
    youth = invite.youth
    sent_to_current = invite.email == youth.parent_email if invite.email else invite.phone == youth.parent_phone
    if not sent_to_current or youth.type != User.Type.YOUTH or not youth.is_active:
        return None
    return invite


def accept(invite, user):
    """Links the user to the invite's youth as a parent. The invite works once."""
    youth = invite.youth
    invite.delete()
    if not user.is_parent:
        user.is_parent = True
        user.save(update_fields=['is_parent'])
    if not Link.objects.filter(manager=user, member=youth, deleted=False).exists():
        Link.objects.create(
            manager=user, member=youth, role=Link.Role.PARENT, relationship=Link.Relationship.PARENT,
            updated_at=timezone.now(), version=next_version(),
        )
