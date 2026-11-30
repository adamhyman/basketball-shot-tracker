from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import render
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .backends import find_user
from .codes import send_code, use_code
from .login_links import create_link, use_link
from .models import Link, User, VerificationCode, normalize_email, normalize_phone


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def logged_in(user, code=status.HTTP_200_OK):
    token, _ = Token.objects.get_or_create(user=user)
    return Response({'token': token.key, 'user': user.to_json()}, status=code)


@api_view(['POST'])
@permission_classes([AllowAny])
def register(request):
    data = request.data
    try:
        email = normalize_email(data.get('email'))
        phone = normalize_phone(data.get('phone'))
    except ValidationError as e:
        return error(e.messages[0])
    if not email and not phone:
        return error('Enter an email or phone number.')
    if data.get('type') not in User.Type.values:
        return error('Choose Player, Coach, Youth, or Parent.')
    existing = (email and User.objects.filter(email=email).first()) or (
        phone and User.objects.filter(phone=phone).first()
    )
    if existing:
        if not existing.claimed:
            return error('You were already added by a coach or parent. Claim your account instead.', 409)
        return error('An account with this email or phone number already exists.', 409)

    user = User(
        first_name=str(data.get('firstName') or '').strip()[:150],
        last_name=str(data.get('lastName') or '').strip()[:150],
        email=email,
        phone=phone,
        type=data['type'],
    )
    password = data.get('password') or ''
    try:
        validate_password(password, user)
    except ValidationError as e:
        return error(' '.join(e.messages))
    user.set_password(password)
    try:
        user.save()
    except IntegrityError:  # someone else registered the same email or phone a moment ago
        return error('An account with this email or phone number already exists.', 409)
    if email:
        send_code(user, VerificationCode.Purpose.VERIFY_EMAIL)
    return logged_in(user, status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([AllowAny])
def login(request):
    user = authenticate(request, identifier=request.data.get('identifier'), password=request.data.get('password'))
    if user is None:
        return error('Wrong email, phone number, or password.', status.HTTP_401_UNAUTHORIZED)
    return logged_in(user)


@api_view(['POST'])
def logout(request):
    # The token is shared by all of the user's devices, so this logs them all out.
    Token.objects.filter(user=request.user).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET'])
def me(request):
    return Response(request.user.to_json())


@api_view(['POST'])
@permission_classes([AllowAny])
def claim_start(request):
    """Emails a code to a user who was added by a coach or parent.
    Always answers the same way, so it can't be used to find out who has an account."""
    user = find_user(request.data.get('email'))
    if user and not user.claimed and user.email:
        send_code(user, VerificationCode.Purpose.CLAIM)
    return Response({'detail': 'If that email belongs to an unclaimed account, a code is on its way.'})


@api_view(['POST'])
@permission_classes([AllowAny])
def claim_finish(request):
    data = request.data
    user = find_user(data.get('email'))
    if user is None or user.claimed or not user.email:
        return error('That code is wrong or has expired.')
    password = data.get('password') or ''
    try:
        validate_password(password, user)
    except ValidationError as e:
        return error(' '.join(e.messages))
    with transaction.atomic():
        if not use_code(user, VerificationCode.Purpose.CLAIM, data.get('code')):
            return error('That code is wrong or has expired.')
        user.set_password(password)
        # The code arrived at this address, so the address is verified too.
        user.email_verified = True
        user.save()
    return logged_in(user)


@api_view(['POST'])
def verify_email_start(request):
    user = request.user
    if not user.email:
        return error('Add an email address first.')
    if user.email_verified:
        return error('Your email is already verified.')
    if not send_code(user, VerificationCode.Purpose.VERIFY_EMAIL):
        return error('A code was sent less than a minute ago.', status.HTTP_429_TOO_MANY_REQUESTS)
    return Response({'detail': f'Code sent to {user.email}.'})


@api_view(['POST'])
def verify_email_confirm(request):
    user = request.user
    if not use_code(user, VerificationCode.Purpose.VERIFY_EMAIL, request.data.get('code')):
        return error('That code is wrong or has expired.')
    user.email_verified = True
    user.save(update_fields=['email_verified'])
    return Response(user.to_json())


@api_view(['POST'])
def login_link_create(request):
    """A parent makes a one-time link that logs their youth in on another device.
    Making a new link stops the earlier one from working."""
    youth = User.objects.filter(
        pk=request.data.get('userId'),
        type=User.Type.YOUTH,
        manager_links__manager=request.user,
        manager_links__role=Link.Role.PARENT,
        manager_links__deleted=False,
    ).first()
    if youth is None:
        return error('You can only make login links for your own youth players.', status.HTTP_403_FORBIDDEN)
    token, expires_at = create_link(youth, request.user)
    url = request.build_absolute_uri(reverse('login-link-page', args=[token]))
    return Response(
        {'url': url, 'expiresAt': round(expires_at.timestamp() * 1000)},
        status=status.HTTP_201_CREATED,
    )


def login_link_page(request, token):
    """The page the child opens from email or iMessage. It only hands the token to the app:
    opening it doesn't use up the link, since message apps open links themselves to show previews."""
    app_url = f'{settings.APP_LOGIN_URL}?{urlencode({"token": token})}'
    return render(request, 'accounts/login_link.html', {'app_url': app_url})


@api_view(['POST'])
@permission_classes([AllowAny])
def login_link_use(request):
    with transaction.atomic():
        user = use_link(request.data.get('token'))
    if user is None:
        return error('This login link is wrong, already used, or expired. Ask your parent for a new one.')
    return logged_in(user)
