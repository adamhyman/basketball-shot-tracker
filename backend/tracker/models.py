from django.conf import settings
from django.db import models

from django.db.models import Q

from sync.models import PhoneRecord


class Result(models.TextChoices):
    MADE = 'made', 'Made'
    MADE_FOUL = 'madeFoul', 'Made with foul'
    MISSED = 'missed', 'Missed'
    MISSED_FOUL = 'missedFoul', 'Missed with foul'


class ReboundKind(models.TextChoices):
    OFFENSIVE = 'offensive', 'Offensive'
    DEFENSIVE = 'defensive', 'Defensive'


def unique_client_id(made_by):
    # A clientId only has to be unique among the records one user made.
    return models.UniqueConstraint(
        fields=[made_by, 'client_id'], condition=Q(client_id__isnull=False), name='%(app_label)s_%(class)s_client_id'
    )


class PlayerRecord(PhoneRecord):
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # A coach or parent may record for someone else.
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+'
    )
    date = models.DateTimeField()

    class Meta:
        abstract = True
        constraints = [unique_client_id('recorded_by')]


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


class PracticeLocation(PhoneRecord):
    # Who made it. They, or a coach or parent of the player, may have.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Whose practice place it is.
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    name = models.CharField(max_length=100)
    # [{"id": ..., "name": ...}], with ids made on the phone; sessions refer to them by these ids.
    custom_shots = models.JSONField(default=list)

    class Meta:
        constraints = [unique_client_id('owner')]

    def __str__(self):
        return self.name


class PracticeSession(PhoneRecord):
    # Who recorded it: the player, or their coach or parent.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Who took the shots. Always the location's player.
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    location = models.ForeignKey(PracticeLocation, on_delete=models.CASCADE, related_name='sessions')
    # A practice spot key from the app, or the id of one of the location's custom shots.
    shot = models.CharField(max_length=64)
    made = models.PositiveIntegerField()
    attempts = models.PositiveIntegerField()
    date = models.DateTimeField()

    class Meta:
        constraints = [unique_client_id('owner')]
