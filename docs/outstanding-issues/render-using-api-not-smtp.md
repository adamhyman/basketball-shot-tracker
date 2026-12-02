# Render: sending email through Resend's API, not SMTP

The app still sends every email through Resend. What changed is the way it hands each email to Resend.

## Before: SMTP

SMTP is the standard way email programs pass mail along. Django opened a connection to Resend's mail server
(`smtp.resend.com`) on port 465, logged in with your API key as the password, and handed the email over.

That works from your laptop. But in September 2025, Render started blocking the email ports (25, 465, and 587) on
free-plan servers, mostly to stop spammers. So on Render the connection never got through: each send waited 10
seconds, timed out, and the email was saved as failed.

## Now: Resend's web API

The app now sends each email the way a website or app talks to any online service. It makes a web request to
`https://api.resend.com/emails` with:

- your API key in the `Authorization` header
- the email itself as a small bit of data:

  ```json
  {"from": "Basketball <no-reply@…>", "to": ["pat@example.com"], "subject": "…", "text": "…"}
  ```

Resend replies with an ID for the email, then delivers it. This uses ordinary HTTPS on port 443, the same port every
website uses, so Render doesn't block it.

## Where it lives

- [mail.py](../../backend/accounts/mail.py): the new `ResendBackend` builds and sends that request. It works the same
  way as [sms.py](../../backend/accounts/sms.py), which already sends texts through Twilio over HTTPS.
- [settings.py](../../backend/config/settings.py): with `RESEND_API_KEY` set, Django uses `ResendBackend`. Without it,
  as when you're developing locally, emails still just print in the terminal.

## What stayed the same

- **Sending code:** nothing else in the app changed. Code that sends email still calls Django's normal `send_mail`,
  and the backend takes care of how it goes out.
- **Sent emails:** every email is still saved there. A failed email now shows Resend's actual reason, like "domain
  not verified," instead of a vague timeout.
- **Settings:** you use the same API key and the same `EMAIL_FROM`, so nothing changes in Render's settings.

## Trade-off

The app is now tied to Resend. Switching to another email service would mean writing a small new backend rather than
just changing the SMTP server name. Most services, like Postmark and SendGrid, have similar web APIs, so it would be
about 40 lines of code.
