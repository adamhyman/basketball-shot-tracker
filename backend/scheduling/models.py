from django.conf import settings
from django.db import models

# Availability times are minutes after midnight, in the coach's own time zone: [[540, 720]] is 9 AM to noon.
# A range can name a location as a third item: [540, 720, 3] is 9 AM to noon at location 3.


class CoachAvailability(models.Model):
    """A coach's weekly hours, which repeat every week, and the holidays they take off."""

    coach = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='availability')
    timezone = models.CharField(max_length=64, default='America/Los_Angeles')
    # {"0": [[540, 720]], ...}: Monday is "0" and Sunday is "6".
    weekly = models.JSONField(default=dict)
    # Keys from scheduling.holidays.HOLIDAYS.
    days_off = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'coach availability'

    def __str__(self):
        return f'Availability for {self.coach}'


class DateOverride(models.Model):
    """A coach's hours on one date, in place of their weekly hours and any holiday. No ranges means unavailable."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    date = models.DateField()
    ranges = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['coach', 'date'], name='unique_date_override')]

    def __str__(self):
        return f'{self.coach} on {self.date}'


class CoachLocation(models.Model):
    """A place a coach works. Removing one archives it, so events there keep their location."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coaching_locations')
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200, blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    def to_json(self):
        return {'id': self.id, 'name': self.name, 'address': self.address, 'archived': self.archived}


class CoachEvent(models.Model):
    """Something a coach runs at a set time and place, like a skills clinic. It takes that time out of
    their availability."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coaching_events')
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    date = models.DateField()
    # Minutes after midnight in the coach's time zone.
    start = models.PositiveSmallIntegerField()
    end = models.PositiveSmallIntegerField()
    location = models.ForeignKey(CoachLocation, on_delete=models.PROTECT, related_name='events')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['date', 'start']

    def __str__(self):
        return f'{self.title} on {self.date}'

    def to_json(self):
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'date': self.date.isoformat(),
            'start': self.start,
            'end': self.end,
            'locationId': self.location_id,
            'locationName': self.location.name,
        }
