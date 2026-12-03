"""Text messages, through Twilio when TWILIO_ACCOUNT_SID, TWILIO_FROM, and either TWILIO_AUTH_TOKEN or
TWILIO_API_KEY and TWILIO_API_SECRET are set.
While developing without them, texts are printed in the runserver terminal instead."""

import base64
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings


class Unavailable(Exception):
    """Texting isn't set up on this server."""


def available():
    return bool(settings.TWILIO_ACCOUNT_SID) or settings.DEBUG


def send_text(to, body):
    """Sends a text to a phone number like +15551234567. Raises Unavailable, or OSError if Twilio fails."""
    if not settings.TWILIO_ACCOUNT_SID:
        if not settings.DEBUG:
            raise Unavailable
        sys.stdout.write(f'Text to {to}:\n{body}\n{"-" * 79}\n')
        return
    sid = settings.TWILIO_ACCOUNT_SID
    if settings.TWILIO_API_KEY:
        login = f'{settings.TWILIO_API_KEY}:{settings.TWILIO_API_SECRET}'
    else:
        login = f'{sid}:{settings.TWILIO_AUTH_TOKEN}'
    request = urllib.request.Request(
        f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json',
        data=urllib.parse.urlencode({'To': to, 'From': settings.TWILIO_FROM, 'Body': body}).encode(),
        headers={'Authorization': 'Basic ' + base64.b64encode(login.encode()).decode()},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            json.load(response)
    except urllib.error.HTTPError as e:
        raise OSError(f'Twilio refused the text: {e.read().decode(errors="replace")}') from e
