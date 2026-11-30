"""POST /api/sync/

The phone sends the changes it made since its last sync, plus the cursor from that sync:

    {"cursor": 41, "changes": {"shots": [{"id": ..., "playerId": ..., "updatedAt": ..., ...}], ...}}

The server saves what the user is allowed to change, then answers with everything the user can see
that changed after the cursor (including the user's own changes, as saved), and a new cursor:

    {"cursor": 57, "changes": {...}, "rejected": [{"type": "shots", "id": ..., "reason": ...}]}

Times are milliseconds since 1970, as in the app. To delete a record, send {"id", "updatedAt", "deleted": true}.
With cursor 0 the answer is everything, without deleted records.
"""

import math
from datetime import UTC, datetime

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.invites import email_invite
from accounts.models import Link, User, new_id, normalize_email, normalize_phone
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


class Context:
    def __init__(self, user, request=None):
        self.user = user
        self.request = request
        # Youth added in this sync. Each gets a link to the user unless the phone sent one.
        self.new_youth = []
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

    def finish(self, ctx):
        """Runs after all of this sync's records of this kind are saved."""

    def for_players(self, ids):
        """Everything about these players, for when they become visible to the user."""
        return self.model.objects.none()

    def apply(self, rec, ctx):
        """Saves one record. Returns False if the server already had a newer edit."""
        record_id = rec.get('id')
        if not isinstance(record_id, str) or not 0 < len(record_id) <= 64:
            raise Reject('id must be text of at most 64 characters.')
        updated_at = to_time(rec.get('updatedAt'), 'updatedAt')
        deleting = rec.get('deleted') is True
        saved = self.model.objects.filter(pk=record_id).first()
        if saved is None:
            if deleting:
                return True  # never reached the server, so there is nothing to delete
        elif not self.can_change(saved, ctx):
            raise Reject('Not allowed.')
        elif saved.updated_at >= updated_at:
            return False
        obj = saved or self.model(id=record_id)
        if not deleting:
            for name, value in self.fields(rec, ctx, saved).items():
                setattr(obj, name, value)
        obj.deleted = deleting
        obj.updated_at = updated_at
        obj.version = ctx.version
        obj.save()
        self.after_save(obj, ctx)
        return True

    def changed(self, ctx, cursor, new_cursor):
        records = self.visible(ctx).filter(version__gt=cursor, version__lte=new_cursor)
        return records.filter(deleted=False) if cursor == 0 else records


class Users(Entity):
    model = User

    def visible(self, ctx):
        return User.objects.filter(pk__in=ctx.players)

    def can_change(self, obj, ctx):
        # Your own profile, or someone you added who hasn't claimed their account yet.
        return obj.pk == ctx.user.pk or (not obj.claimed and (obj.pk in ctx.players or obj.created_by_id == ctx.user.pk))

    def apply(self, rec, ctx):
        record_id = rec.get('id')
        if not isinstance(record_id, str) or not 0 < len(record_id) <= 64:
            raise Reject('id must be text of at most 64 characters.')
        if rec.get('deleted') is True:
            raise Reject('Users can\'t be deleted by syncing. Delete the link instead.')
        updated_at = to_time(rec.get('updatedAt'), 'updatedAt')
        obj = User.objects.filter(pk=record_id).first()
        is_new = obj is None
        if obj is None:
            # Someone this user is adding, e.g. a coach adding a player. They can claim the account later.
            obj = User(id=record_id, created_by=ctx.user)
            obj.set_unusable_password()
        elif not self.can_change(obj, ctx):
            raise Reject('Not allowed.')
        elif obj.updated_at >= updated_at:
            return False
        obj.first_name = text(rec, 'firstName', 150, required=False)
        obj.last_name = text(rec, 'lastName', 150, required=False)
        user_type = choice(rec, 'type', User.Type.values)
        if (
            user_type == User.Type.YOUTH
            and (is_new or obj.type != User.Type.YOUTH)
            and ctx.user.type not in (User.Type.COACH, User.Type.PARENT)
        ):
            raise Reject('Only coaches and parents can add youth players.')
        obj.type = user_type
        try:
            email = normalize_email(rec.get('email'))
            phone = normalize_phone(rec.get('phone'))
        except ValidationError as e:
            raise Reject(e.messages[0])
        if email != obj.email:
            obj.email, obj.email_verified = email, False
        if phone != obj.phone:
            obj.phone, obj.phone_verified = phone, False
        invite_parent = False
        if obj.type != User.Type.YOUTH:
            obj.parent_email = obj.parent_phone = None
        elif obj.pk != ctx.user.pk:
            # Only the youth's coach or parent sets these; a youth's own edits leave them alone.
            try:
                parent_email = normalize_email(rec.get('parentEmail'))
                parent_phone = normalize_phone(rec.get('parentPhone'))
            except ValidationError as e:
                raise Reject(f'Parent: {e.messages[0]}')
            invite_parent = bool(parent_email) and parent_email != obj.parent_email
            obj.parent_email, obj.parent_phone = parent_email, parent_phone
        obj.updated_at = updated_at
        try:
            obj.save()
        except IntegrityError:
            raise Reject('That email or phone number belongs to another account.')
        if is_new and obj.type == User.Type.YOUTH:
            ctx.new_youth.append(obj.pk)
            ctx.players.add(obj.pk)
        if invite_parent and ctx.request is not None:
            email_invite(ctx.request, obj, ctx.user)
        return True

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
        if rec.get('managerId') != ctx.user.pk:
            raise Reject('managerId must be you.')
        member_id = rec.get('memberId')
        if obj is not None:
            if member_id != obj.member_id:
                raise Reject('memberId can\'t be changed.')
        else:
            # For now you can only link users you added. Linking existing accounts needs an invite.
            if not User.objects.filter(pk=member_id, created_by=ctx.user).exists():
                raise Reject('You can only link users you added.')
        return {
            'manager': ctx.user,
            'member_id': member_id,
            'role': choice(rec, 'role', Link.Role.values),
        }

    def after_save(self, obj, ctx):
        if obj.deleted:
            ctx.players.discard(obj.member_id)
        else:
            ctx.players.add(obj.member_id)

    def finish(self, ctx):
        # A youth is always linked to the coach or parent who added them.
        for youth_id in ctx.new_youth:
            if not Link.objects.filter(manager=ctx.user, member_id=youth_id, deleted=False).exists():
                Link.objects.create(
                    id=new_id(), manager=ctx.user, member_id=youth_id, role=ctx.user.type,
                    updated_at=timezone.now(), version=ctx.version,
                )

    def to_json(self, obj):
        return {
            'id': obj.id,
            'managerId': obj.manager_id,
            'memberId': obj.member_id,
            'role': obj.role,
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


class PlayerRecords(Entity):
    def visible(self, ctx):
        return self.model.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def fields(self, rec, ctx, obj):
        player_id = rec.get('playerId')
        if player_id not in ctx.players:
            raise Reject('You can\'t record for that player.')
        fields = {'player_id': player_id, 'date': to_time(rec.get('date'), 'date')}
        if obj is None:
            fields['recorded_by'] = ctx.user
        return fields | self.own_fields(rec)

    def own_fields(self, rec):
        return {}

    def for_players(self, ids):
        return self.model.objects.filter(player_id__in=ids, deleted=False)

    def to_json(self, obj):
        return {
            'id': obj.id,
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

    def visible(self, ctx):
        return PracticeLocation.objects.filter(owner=ctx.user)

    def can_change(self, obj, ctx):
        return obj.owner_id == ctx.user.pk

    def fields(self, rec, ctx, obj):
        custom_shots = rec.get('customShots', [])
        if not isinstance(custom_shots, list) or not all(
            isinstance(c, dict) and isinstance(c.get('id'), str) and isinstance(c.get('name'), str)
            for c in custom_shots
        ):
            raise Reject('customShots must be a list of {id, name}.')
        return {
            'owner': ctx.user,
            'name': text(rec, 'name', 100),
            'custom_shots': [{'id': c['id'][:64], 'name': c['name'][:100]} for c in custom_shots],
        }

    def to_json(self, obj):
        return {
            'id': obj.id,
            'name': obj.name,
            'customShots': obj.custom_shots,
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


class PracticeSessions(Entity):
    model = PracticeSession

    def visible(self, ctx):
        return PracticeSession.objects.filter(owner=ctx.user)

    def can_change(self, obj, ctx):
        return obj.owner_id == ctx.user.pk

    def fields(self, rec, ctx, obj):
        location_id = rec.get('locationId')
        if not PracticeLocation.objects.filter(pk=location_id, owner=ctx.user).exists():
            raise Reject('Unknown locationId.')
        made, attempts = count(rec, 'made'), count(rec, 'attempts')
        if made > attempts:
            raise Reject('made can\'t be more than attempts.')
        return {
            'owner': ctx.user,
            'location_id': location_id,
            'shot': text(rec, 'shot', 64),
            'made': made,
            'attempts': attempts,
            'date': to_time(rec.get('date'), 'date'),
        }

    def to_json(self, obj):
        return {
            'id': obj.id,
            'locationId': obj.location_id,
            'shot': obj.shot,
            'made': obj.made,
            'attempts': obj.attempts,
            'date': to_ms(obj.date),
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


# Saved in this order, so a new player's user and link exist before their shots.
ENTITIES = {
    'users': Users(),
    'links': Links(),
    'practiceLocations': PracticeLocations(),
    'practiceSessions': PracticeSessions(),
    'shots': Shots(),
    'freeThrows': FreeThrows(),
    'rebounds': Rebounds(),
}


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
                        if not entity.apply(rec, ctx):
                            stale[key].add(rec['id'])
                except Reject as e:
                    rejected.append({'type': key, 'id': rec.get('id') if isinstance(rec, dict) else None, 'reason': str(e)})
                except IntegrityError:
                    rejected.append({'type': key, 'id': rec.get('id'), 'reason': 'Conflicts with another record.'})
            entity.finish(ctx)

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
            result[key] = [entity.to_json(obj) for obj in records.distinct()]
        # People who manage this user (coaches, parents): names only.
        managers = User.objects.filter(member_links__member=request.user, member_links__deleted=False)
        result['managers'] = [u.to_json(full=False) for u in managers.distinct()]

    return Response({'cursor': new_cursor, 'changes': result, 'rejected': rejected})
