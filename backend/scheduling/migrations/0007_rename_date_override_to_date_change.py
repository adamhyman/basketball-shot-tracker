from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0006_rename_coach_availability_to_coach_schedule'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameModel(old_name='DateOverride', new_name='DateChange'),
        migrations.RemoveConstraint(model_name='datechange', name='unique_date_override'),
        migrations.AddConstraint(
            model_name='datechange',
            constraint=models.UniqueConstraint(fields=('coach', 'date'), name='unique_date_change'),
        ),
    ]
