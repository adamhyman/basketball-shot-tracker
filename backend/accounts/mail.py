"""Sending email, and email backends that also save each email in the SentEmail table. settings.MAILERS uses
the backends."""

from django.core.mail import EmailMessage
from django.core.mail.backends.console import EmailBackend as BaseConsoleBackend
from django.core.mail.backends.smtp import EmailBackend as BaseSmtpBackend


def send(subject, body, to, email_type, triggered_by=None):
    """Sends a plain text email to one address. email_type is a SentEmail.Type; triggered_by is the user whose
    action sent it, or None for the system. Both are saved with the email, not sent with it."""
    message = EmailMessage(subject, body, None, [to])
    message.email_type = email_type
    message.triggered_by = triggered_by
    message.send()


class RecordingMixin:
    # What a message that went out without an error counts as.
    delivered_status = 'sent'

    def send_messages(self, email_messages):
        try:
            count = super().send_messages(email_messages)
        except Exception as e:
            self.record(email_messages, 'failed', repr(e))
            raise
        # With fail_silently, SMTP reports failures only by sending fewer than it was given.
        sent = len(email_messages or []) if count is None else count
        self.record(email_messages, self.delivered_status if sent else 'failed', '' if sent else 'Not sent.')
        return count

    def record(self, email_messages, status, error):
        from .models import SentEmail

        SentEmail.objects.bulk_create([
            SentEmail(
                to=', '.join([*m.to, *m.cc, *m.bcc]),
                from_email=m.from_email or '',
                subject=m.subject,
                body=m.body,
                html=next((content for content, mimetype in getattr(m, 'alternatives', []) if mimetype == 'text/html'), ''),
                status=status,
                error=error,
                email_type=getattr(m, 'email_type', SentEmail.Type.OTHER),
                triggered_by=getattr(m, 'triggered_by', None),
            )
            for m in email_messages or []
        ])


class SmtpBackend(RecordingMixin, BaseSmtpBackend):
    pass


class ConsoleBackend(RecordingMixin, BaseConsoleBackend):
    delivered_status = 'printed'
