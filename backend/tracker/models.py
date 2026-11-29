from django.conf import settings
from django.db import models

from sync.models import SyncedModel


class Result(models.TextChoices):
    MADE = 'made', 'Made'
    MADE_FOUL = 'madeFoul', 'Made with foul'
    MISSED = 'missed', 'Missed'
    MISSED_FOUL = 'missedFoul', 'Missed with foul'


class ReboundKind(models.TextChoices):
    OFFENSIVE = 'offensive', 'Offensive'
    DEFENSIVE = 'defensive', 'Defensive'


class PlayerRecord(SyncedModel):
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # A coach or parent may record for someone else.
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+'
    )
    date = models.DateTimeField()

    class Meta:
        abstract = True


class Shot(PlayerRecord):
    # x: 0..50 ft (left to right), y: 0..94 ft (near baseline up)
    x = models.FloatField()
    y = models.FloatField()
    result = models.CharField(max_length=10, choices=Result.choices)


class FreeThrow(PlayerRecord):
    made = models.BooleanField()


class Rebound(PlayerRecord):
    # Rebounds saved before the split have no kind.
    kind = models.CharField(max_length=10, choices=ReboundKind.choices, null=True, blank=True)


class PracticeLocation(SyncedModel):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    name = models.CharField(max_length=100)
    # [{"id": ..., "name": ...}]
    custom_shots = models.JSONField(default=list)

    def __str__(self):
        return self.name


class PracticeSession(SyncedModel):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    location = models.ForeignKey(PracticeLocation, on_delete=models.CASCADE, related_name='sessions')
    # A practice spot key from the app, or the id of one of the location's custom shots.
    shot = models.CharField(max_length=64)
    made = models.PositiveIntegerField()
    attempts = models.PositiveIntegerField()
    date = models.DateTimeField()
