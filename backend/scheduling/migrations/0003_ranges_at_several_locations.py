# A range's location was one id, [540, 720, 3]. Now it's a list, [540, 720, [3]], so a time can be at several.

from django.db import migrations


def to_lists(ranges):
    return [[r[0], r[1], [r[2]]] if len(r) == 3 and isinstance(r[2], int) else r for r in ranges]


def forwards(apps, schema_editor):
    for settings in apps.get_model('scheduling', 'CoachAvailability').objects.all():
        settings.weekly = {day: to_lists(ranges) for day, ranges in settings.weekly.items()}
        settings.save(update_fields=['weekly'])
    for override in apps.get_model('scheduling', 'DateOverride').objects.all():
        override.ranges = to_lists(override.ranges)
        override.save(update_fields=['ranges'])


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0002_locations_and_events'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
