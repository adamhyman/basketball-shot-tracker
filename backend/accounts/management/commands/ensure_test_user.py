from django.conf import settings
from django.core.management.base import BaseCommand

from accounts.backends import TEST_ACCOUNT_EMAIL
from accounts.models import User


class Command(BaseCommand):
    help = (
        'While developing, creates a coach account that logs in as "q" with the code 000000 (and password "q" '
        'in the admin). '
        'Does nothing when DEBUG is off, so it never exists on the real server.'
    )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            self.stderr.write('DEBUG is off, so no test account was created.')
            return
        if User.objects.filter(email=TEST_ACCOUNT_EMAIL).exists():
            self.stdout.write('The test account already exists.')
            return
        # "q" isn't a real email, so this skips create_user's email check.
        user = User(email=TEST_ACCOUNT_EMAIL, first_name='Test', last_name='Coach', type=User.Type.COACH, claimed=True)
        user.set_password('q')
        user.save()
        self.stdout.write('Created the test account: log in as q with the code 000000.')
