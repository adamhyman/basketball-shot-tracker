from django.conf import settings
from django.db import migrations, models
from django.db.models import F


def players_from_owners(apps, schema_editor):
    # Until now, people only recorded their own practice.
    for name in ('PracticeLocation', 'PracticeSession'):
        apps.get_model('tracker', name).objects.update(player=F('owner'))


class Migration(migrations.Migration):

    dependencies = [
        ('tracker', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='practicelocation',
            name='player',
            field=models.ForeignKey(null=True, on_delete=models.CASCADE, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='practicesession',
            name='player',
            field=models.ForeignKey(null=True, on_delete=models.CASCADE, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(players_from_owners, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='practicelocation',
            name='player',
            field=models.ForeignKey(on_delete=models.CASCADE, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name='practicesession',
            name='player',
            field=models.ForeignKey(on_delete=models.CASCADE, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
    ]
