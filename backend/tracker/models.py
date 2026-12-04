from django.conf import settings
from django.db import models

from django.db.models import Q

from sync.models import PhoneRecord

from .sports import BASKETBALL


def unique_client_id(made_by):
    # A clientId only has to be unique among the records one user made.
    return models.UniqueConstraint(
        fields=[made_by, 'client_id'], condition=Q(client_id__isnull=False), name='%(app_label)s_%(class)s_client_id'
    )


class Stat(PhoneRecord):
    """Something a player did in a game, like a shot, a free throw, or a rebound. What each sport records is in
    sports.py."""

    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # A coach or parent may record for someone else.
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+'
    )
    date = models.DateTimeField()
    sport = models.CharField(max_length=20, default=BASKETBALL)
    kind = models.CharField(max_length=20)
    # Where on the field it happened, in the sport's field units, for kinds that have a place.
    x = models.FloatField(null=True, blank=True)
    y = models.FloatField(null=True, blank=True)
    # How it went, from the kind's outcomes. Blank when the kind has none, or it wasn't recorded.
    outcome = models.CharField(max_length=20, blank=True)
    # Anything else a sport records about it.
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [unique_client_id('recorded_by')]


class PracticeLocation(PhoneRecord):
    # Who made it. They, or a coach or parent of the player, may have.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Whose practice place it is.
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    sport = models.CharField(max_length=20, default=BASKETBALL)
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
    # Always the location's sport.
    sport = models.CharField(max_length=20, default=BASKETBALL)
    # A practice spot key from the app, or the id of one of the location's custom shots.
    shot = models.CharField(max_length=64)
    made = models.PositiveIntegerField()
    attempts = models.PositiveIntegerField()
    date = models.DateTimeField()

    class Meta:
        constraints = [unique_client_id('owner')]


class DrillSession(PhoneRecord):
    """Sets of one drill, like ball handling, that a player did on one day. The drills, and what a set of each is,
    are listed in the app (frontend/src/drills.ts)."""

    # Who recorded it: the player, or their coach or parent.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    sport = models.CharField(max_length=20, default=BASKETBALL)
    # A drill id from the app.
    drill = models.CharField(max_length=64)
    sets = models.PositiveIntegerField()
    date = models.DateTimeField()

    class Meta:
        constraints = [unique_client_id('owner')]
