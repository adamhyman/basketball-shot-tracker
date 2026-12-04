from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0005_event_link_name'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameModel(old_name='CoachAvailability', new_name='CoachSchedule'),
        migrations.AlterModelOptions(name='coachschedule', options={}),
        migrations.AlterField(
            model_name='coachschedule',
            name='coach',
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.CASCADE, related_name='coach_schedule', to=settings.AUTH_USER_MODEL
            ),
        ),
    ]
