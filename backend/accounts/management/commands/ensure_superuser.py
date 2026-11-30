import os

from django.core.management.base import BaseCommand

from accounts.models import User, normalize_email


class Command(BaseCommand):
    help = (
        'Makes the account in DJANGO_SUPERUSER_EMAIL a superuser, creating it with '
        'DJANGO_SUPERUSER_PASSWORD if it does not exist. Does nothing when they are not set. '
        "Never changes an existing account's password, so it is safe to run on every start."
    )

    def handle(self, *args, **options):
        email = normalize_email(os.environ.get('DJANGO_SUPERUSER_EMAIL'))
        password = os.environ.get('DJANGO_SUPERUSER_PASSWORD')
        if not email:
            return
        user = User.objects.filter(email=email).first()
        if user is None:
            if not password:
                self.stderr.write('DJANGO_SUPERUSER_PASSWORD is not set, so no superuser was created.')
                return
            User.objects.create_superuser(email, password)
            self.stdout.write(f'Created superuser {email}.')
        elif not (user.is_staff and user.is_superuser):
            user.is_staff = user.is_superuser = True
            user.save(update_fields=['is_staff', 'is_superuser'])
            self.stdout.write(f'Made {email} a superuser.')
