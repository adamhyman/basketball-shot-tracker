from django.db import migrations, models


def roles_from_types(apps, schema_editor):
    # Each adult had one type; now it's one of their roles, and their type is just "adult".
    User = apps.get_model('accounts', 'User')
    for role in ('player', 'coach', 'parent'):
        User.objects.filter(type=role).update(**{f'is_{role}': True, 'type': 'adult'})


def types_from_roles(apps, schema_editor):
    User = apps.get_model('accounts', 'User')
    for role in ('player', 'parent', 'coach'):
        User.objects.filter(type='adult', **{f'is_{role}': True}).update(type=role)
    User.objects.filter(type='adult').update(type='player')


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0006_login_codes'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='is_player',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='user',
            name='is_coach',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='user',
            name='is_parent',
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name='user',
            name='type',
            field=models.CharField(choices=[('adult', 'Adult'), ('youth', 'Youth')], default='adult', max_length=10),
        ),
        migrations.RunPython(roles_from_types, types_from_roles),
    ]
