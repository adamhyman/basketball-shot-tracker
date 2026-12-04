"""POST /api/sync/

The phone sends the changes it made since its last sync, plus the cursor from that sync:

    {"cursor": 41, "changes": {"shots": [{"clientId": "a1", "playerId": 7, "updatedAt": ..., ...}], ...}}

Ids are whole numbers the server assigns. A record the phone made, maybe while offline, doesn't have one
yet, so the phone sends it with a clientId instead: text of up to 64 characters that's unique among the
records that user made. Sending a clientId again updates that record instead of adding another, so a sync
that failed partway can simply be sent again. Records that have synced are sent with their id.

Phones can make shots, free throws, rebounds, practice locations, and practice sessions. They can't make
users or links: accounts are made online (signing up, or POST /api/auth/youth/), and the server makes
links. Syncing can edit users, change how a parent or guardian is related to a player, and delete links.

A practice session names its location by locationId, or by locationClientId when the phone made the
location and hasn't learned its id yet. Practice locations and sessions belong to a player (playerId, or the
user if left off), and the player's coaches and parents can record them too. A session's player is its location's.

The server saves what the user is allowed to change, then answers with everything the user can see that
changed after the cursor (including the user's own changes, as saved, with their ids and clientIds), and a
new cursor:

    {"cursor": 57, "changes": {...}, "rejected": [{"type": "shots", "id": null, "clientId": "a1", "reason": ...}]}

Times are milliseconds since 1970, as in the app. To delete a record, send {"id", "updatedAt", "deleted": true}.
With cursor 0 the answer is everything, without deleted records.
"""

import math
from datetime import UTC, datetime

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.invites import email_invite
from accounts.models import Link, User, family_decides
from accounts.profiles import apply_profile, parse_id
from tracker.models import FreeThrow, PracticeLocation, PracticeSession, Rebound, ReboundKind, Result, Shot

from .models import current_version, next_version


class Reject(Exception):
    """The record can't be saved; the reason goes back to the phone."""


def to_time(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Reject(f'{field} must be a time in milliseconds.')
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        raise Reject(f'{field} is out of range.')


def to_ms(dt):
    return round(dt.timestamp() * 1000)


def text(rec, field, max_length, required=True):
    value = rec.get(field)
    if value is None and not required:
        return ''
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > max_length:
        raise Reject(f'{field} must be text of at most {max_length} characters.')
    return value.strip()


def number(rec, field, low, high):
    value = rec.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise Reject(f'{field} must be a number from {low} to {high}.')
    return value


def count(rec, field):
    value = rec.get(field)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Reject(f'{field} must be a whole number of at least 0.')
    return value


def choice(rec, field, choices, required=True):
    value = rec.get(field)
    if value is None and not required:
        return None
    if value not in choices:
        raise Reject(f'{field} must be one of {", ".join(choices)}.')
    return value


def client_id_of(rec, field='clientId'):
    value = rec.get(field)
    if not isinstance(value, str) or not 0 < len(value) <= 64:
        raise Reject(f'{field} must be text of at most 64 characters.')
    return value


class Context:
    def __init__(self, user, request=None):
        self.user = user
        self.request = request
        # Users whose data this user can see and record: themselves plus the users they manage.
        self.players = {user.pk} | set(
            Link.objects.filter(manager=user, deleted=False).values_list('member_id', flat=True)
        )
        # Stamped on every record saved in this sync. Taken before any record is saved, outside the
        # per-record savepoints, so a rejected record can't roll the counter back.
        self.version = None


class Entity:
    """How one kind of record is checked, saved, and sent to phones."""

    model = None
    # The field naming the user who made a record, which scopes its clientId. None if phones can't make them.
    made_by = None

    def visible(self, ctx):
        """Records this user can see."""
        raise NotImplementedError

    def can_change(self, obj, ctx):
        raise NotImplementedError

    def fields(self, rec, ctx, obj):
        """Model fields from a phone's record. obj is the saved record, or None for a new one."""
        raise NotImplementedError

    def to_json(self, obj):
        raise NotImplementedError

    def after_save(self, obj, ctx):
        pass

    def for_players(self, ids):
        """Everything about these players, for when they become visible to the user."""
        return self.model.objects.none()

    def find(self, rec, ctx):
        """The saved record this one is about: by id, or by clientId among the user's records.
        None for a new record."""
        if rec.get('id') is not None:
            pk = parse_id(rec['id'])
            saved = self.model.objects.filter(pk=pk).first() if pk else None
            if saved is None:
                raise Reject('No record has that id.')
            return saved
        if self.made_by is None:
            raise Reject('Send the id of a saved record. These can\'t be made by syncing.')
        return self.model.objects.filter(**{self.made_by: ctx.user, 'client_id': client_id_of(rec)}).first()

    def apply(self, rec, ctx):
        """Saves one record. Returns the record's id if the server already had a newer edit, else None."""
        updated_at = to_time(rec.get('updatedAt'), 'updatedAt')
        deleting = rec.get('deleted') is True
        saved = self.find(rec, ctx)
        if saved is None:
            if deleting:
                return None  # never reached the server, so there is nothing to delete
        elif not self.can_change(saved, ctx):
            raise Reject('Not allowed.')
        elif saved.updated_at >= updated_at:
            return saved.pk
        obj = saved or self.model(client_id=rec['clientId'], **{self.made_by: ctx.user})
        if not deleting:
            for name, value in self.fields(rec, ctx, saved).items():
                setattr(obj, name, value)
        obj.deleted = deleting
        obj.updated_at = updated_at
        obj.version = ctx.version
        obj.save()
        self.after_save(obj, ctx)
        return None

    def changed(self, ctx, cursor, new_cursor):
        records = self.visible(ctx).filter(version__gt=cursor, version__lte=new_cursor)
        return records.filter(deleted=False) if cursor == 0 else records


class Users(Entity):
    model = User

    def visible(self, ctx):
        return User.objects.filter(pk__in=ctx.players)

    def can_change(self, obj, ctx):
        # Your own profile, or someone you manage or added who hasn't claimed their account yet.
        return obj.pk == ctx.user.pk or (not obj.claimed and (obj.pk in ctx.players or obj.created_by_id == ctx.user.pk))

    def apply(self, rec, ctx):
        if rec.get('id') is None:
            raise Reject('Add youth players with POST /api/auth/youth/, not by syncing.')
        if rec.get('deleted') is True:
            raise Reject('Users can\'t be deleted by syncing. Delete the link instead.')
        updated_at = to_time(rec.get('updatedAt'), 'updatedAt')
        obj = self.find(rec, ctx)
        if not self.can_change(obj, ctx):
            raise Reject('Not allowed.')
        if obj.type == User.Type.YOUTH and obj.pk != ctx.user.pk and not family_decides(obj, ctx.user):
            raise Reject(f"Only {obj.first_name or 'this player'}'s family can change their profile.")
        if obj.updated_at >= updated_at:
            return obj.pk
        if rec.get('type', obj.type) != obj.type:
            raise Reject('Change account types with POST /api/auth/account-type/, not by syncing.')
        try:
            invite_parent = apply_profile(obj, rec, ctx.user)
        except ValidationError as e:
            raise Reject(e.messages[0])
        obj.updated_at = updated_at
        try:
            obj.save()
        except IntegrityError:
            raise Reject('That email or phone number belongs to another account.')
        if invite_parent and ctx.request is not None:
            email_invite(ctx.request, obj, ctx.user)
        return None

    def changed(self, ctx, cursor, new_cursor):
        return self.visible(ctx).filter(version__gt=cursor, version__lte=new_cursor)

    def for_players(self, ids):
        return User.objects.filter(pk__in=ids)

    def to_json(self, obj):
        return obj.to_json()


class Links(Entity):
    model = Link

    def visible(self, ctx):
        return Link.objects.filter(Q(manager=ctx.user) | Q(member=ctx.user))

    def can_change(self, obj, ctx):
        return obj.manager_id == ctx.user.pk

    def fields(self, rec, ctx, obj):
        # Only family can change how they're related to the player; nothing else about a link changes by syncing.
        if set(rec) - {'id', 'updatedAt', 'deleted', 'relationship'} or 'relationship' not in rec:
            raise Reject('Links can only be deleted, or have their relationship changed, by syncing.')
        if obj.role != Link.Role.PARENT:
            raise Reject('Only a parent or guardian has a relationship to change.')
        if rec['relationship'] not in Link.Relationship.values:
            raise Reject('Choose how you\'re related to them from the list.')
        return {'relationship': rec['relationship']}

    def after_save(self, obj, ctx):
        if obj.deleted:
            ctx.players.discard(obj.member_id)

    def to_json(self, obj):
        return obj.to_json()


class PlayerRecords(Entity):
    made_by = 'recorded_by'

    def visible(self, ctx):
        return self.model.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def fields(self, rec, ctx, obj):
        player_id = rec.get('playerId')
        if parse_id(player_id) is None or player_id not in ctx.players:
            raise Reject('You can\'t record for that player.')
        return {'player_id': player_id, 'date': to_time(rec.get('date'), 'date')} | self.own_fields(rec)

    def own_fields(self, rec):
        return {}

    def for_players(self, ids):
        return self.model.objects.filter(player_id__in=ids, deleted=False)

    def to_json(self, obj):
        return {
            'id': obj.id,
            'clientId': obj.client_id,
            'playerId': obj.player_id,
            'date': to_ms(obj.date),
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        } | self.own_json(obj)

    def own_json(self, obj):
        return {}


class Shots(PlayerRecords):
    model = Shot

    def own_fields(self, rec):
        return {
            'x': number(rec, 'x', 0, 50),
            'y': number(rec, 'y', 0, 94),
            'result': choice(rec, 'result', Result.values),
        }

    def own_json(self, obj):
        return {'x': obj.x, 'y': obj.y, 'result': obj.result}


class FreeThrows(PlayerRecords):
    model = FreeThrow

    def own_fields(self, rec):
        if not isinstance(rec.get('made'), bool):
            raise Reject('made must be true or false.')
        return {'made': rec['made']}

    def own_json(self, obj):
        return {'made': obj.made}


class Rebounds(PlayerRecords):
    model = Rebound

    def own_fields(self, rec):
        return {'kind': choice(rec, 'kind', ReboundKind.values, required=False)}

    def own_json(self, obj):
        return {'kind': obj.kind} if obj.kind else {}


class PracticeLocations(Entity):
    model = PracticeLocation
    made_by = 'owner'

    def visible(self, ctx):
        return PracticeLocation.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def for_players(self, ids):
        return PracticeLocation.objects.filter(player_id__in=ids, deleted=False)

    def fields(self, rec, ctx, obj):
        player_id = rec.get('playerId', obj.player_id if obj else ctx.user.pk)
        if parse_id(player_id) is None or player_id not in ctx.players:
            raise Reject('You can\'t record for that player.')
        custom_shots = rec.get('customShots', [])
        if not isinstance(custom_shots, list) or not all(
            isinstance(c, dict) and isinstance(c.get('id'), str) and isinstance(c.get('name'), str)
            for c in custom_shots
        ):
            raise Reject('customShots must be a list of {id, name}.')
        return {
            'player_id': player_id,
            'name': text(rec, 'name', 100),
            'custom_shots': [{'id': c['id'][:64], 'name': c['name'][:100]} for c in custom_shots],
        }

    def to_json(self, obj):
        return {
            'id': obj.id,
            'clientId': obj.client_id,
            'playerId': obj.player_id,
            'name': obj.name,
            'customShots': obj.custom_shots,
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


class PracticeSessions(Entity):
    model = PracticeSession
    made_by = 'owner'

    def visible(self, ctx):
        return PracticeSession.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def for_players(self, ids):
        return PracticeSession.objects.filter(player_id__in=ids, deleted=False)

    def fields(self, rec, ctx, obj):
        locations = PracticeLocation.objects.filter(player_id__in=ctx.players)
        if rec.get('locationId') is not None:
            location = locations.filter(pk=parse_id(rec['locationId']) or 0).first()
        else:
            location = locations.filter(owner=ctx.user, client_id=client_id_of(rec, 'locationClientId')).first()
        if location is None:
            raise Reject('Unknown location.')
        made, attempts = count(rec, 'made'), count(rec, 'attempts')
        if made > attempts:
            raise Reject('made can\'t be more than attempts.')
        return {
            'location': location,
            'player_id': location.player_id,
            'shot': text(rec, 'shot', 64),
            'made': made,
            'attempts': attempts,
            'date': to_time(rec.get('date'), 'date'),
        }

    def to_json(self, obj):
        return {
            'id': obj.id,
            'clientId': obj.client_id,
            'playerId': obj.player_id,
            'locationId': obj.location_id,
            'shot': obj.shot,
            'made': obj.made,
            'attempts': obj.attempts,
            'date': to_ms(obj.date),
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


# Saved in this order, so a location exists before the sessions at it.
ENTITIES = {
    'users': Users(),
    'links': Links(),
    'practiceLocations': PracticeLocations(),
    'practiceSessions': PracticeSessions(),
    'shots': Shots(),
    'freeThrows': FreeThrows(),
    'rebounds': Rebounds(),
}


def describe(rec):
    """How a rejected record is identified back to the phone."""
    if not isinstance(rec, dict):
        return {'id': None, 'clientId': None}
    return {'id': rec.get('id'), 'clientId': rec.get('clientId')}


@api_view(['POST'])
def sync(request):
    cursor = request.data.get('cursor', 0)
    changes = request.data.get('changes') or {}
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0 or not isinstance(changes, dict):
        return Response({'error': 'Send {"cursor": number, "changes": {...}}.'}, status=400)

    with transaction.atomic():
        ctx = Context(request.user, request)
        if any(changes.get(key) for key in ENTITIES):
            ctx.version = next_version()
        rejected = []
        # Records where the server had a newer edit; they're sent back so the phone catches up.
        stale = {key: set() for key in ENTITIES}
        for key, entity in ENTITIES.items():
            records = changes.get(key) or []
            if not isinstance(records, list):
                return Response({'error': f'changes.{key} must be a list.'}, status=400)
            for rec in records:
                try:
                    if not isinstance(rec, dict):
                        raise Reject('Each record must be an object.')
                    with transaction.atomic():
                        newer = entity.apply(rec, ctx)
                    if newer is not None:
                        stale[key].add(newer)
                except Reject as e:
                    rejected.append({'type': key, **describe(rec), 'reason': str(e)})
                except IntegrityError:
                    rejected.append({'type': key, **describe(rec), 'reason': 'Conflicts with another record.'})

        new_cursor = current_version()
        # Players linked since the cursor: send their whole history, not just recent changes.
        new_players = set()
        if cursor:
            new_players = set(
                Link.objects.filter(manager=request.user, deleted=False, version__gt=cursor).values_list(
                    'member_id', flat=True
                )
            )
        result = {}
        for key, entity in ENTITIES.items():
            records = entity.changed(ctx, cursor, new_cursor)
            if stale[key]:
                records = records | entity.visible(ctx).filter(pk__in=stale[key])
            if new_players:
                records = records | entity.for_players(new_players)
            result[key] = [entity.to_json(obj) for obj in records.distinct().order_by('pk')]
        # The coaches and parents following this user: names only. Also sent as managers, for phone apps from
        # before it was renamed.
        followers = User.objects.filter(member_links__member=request.user, member_links__deleted=False)
        result['followers'] = result['managers'] = [u.to_json(full=False) for u in followers.distinct()]

    return Response({'cursor': new_cursor, 'changes': result, 'rejected': rejected})
