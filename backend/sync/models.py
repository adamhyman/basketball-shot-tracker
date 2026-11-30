from django.db import models


class SyncCounter(models.Model):
    """A single row counting changes. Every saved change is stamped with the next value,
    so a phone can ask for everything after the last value it saw."""

    value = models.BigIntegerField(default=0)


def next_version():
    # Call this inside the transaction that saves the change. The counter row stays locked until
    # that transaction commits, so versions become visible in order and a phone never skips one.
    counter, _ = SyncCounter.objects.select_for_update().get_or_create(pk=1)
    counter.value += 1
    counter.save(update_fields=['value'])
    return counter.value


def current_version():
    return SyncCounter.objects.filter(pk=1).values_list('value', flat=True).first() or 0


class SyncedModel(models.Model):
    """A record phones keep a copy of. Its id is a number the server assigns."""

    # When the edit was made. If two phones edit the same record, the newer edit wins.
    updated_at = models.DateTimeField()
    version = models.BigIntegerField(db_index=True)
    # Deleted records are kept, so other phones learn about the delete.
    deleted = models.BooleanField(default=False)

    class Meta:
        abstract = True


class PhoneRecord(SyncedModel):
    """A record a phone can make offline. Until it syncs, the phone knows it only by its clientId, a key
    the phone made up. The server keeps that key so a sync sent twice doesn't save the record twice,
    and sends it back with the record so the phone can learn the record's id."""

    client_id = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        abstract = True
