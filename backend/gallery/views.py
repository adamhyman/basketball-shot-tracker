"""Friends, uploads, tags, and abuse reports.

A youth's parents answer for them: friend requests to a youth, a youth's own friend requests, and tags of a youth
all go to the youth's parents. Each step leaves a Notification for whoever has to answer it.
"""

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponseRedirect
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.models import Link, Notification, User
from accounts.profiles import parse_id

from .models import AbuseReport, Friendship, Media, MediaTag

MAX_PHOTO_BYTES = 15 * 1024 * 1024
MAX_VIDEO_BYTES = 100 * 1024 * 1024
MAX_TAGS = 30


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def first_name(user):
    return user.first_name or 'They'


def parents_of(user):
    return list(User.objects.filter(member_links__member=user, member_links__role=Link.Role.PARENT, member_links__deleted=False))


def answerers(user):
    """Who answers friend requests and tags for this person: themselves, or a youth's parents."""
    return parents_of(user) if user.type == User.Type.YOUTH else [user]


def notify(users, kind, **about):
    Notification.objects.bulk_create([Notification(user=u, kind=kind, **about) for u in users])


def mark_answered(**about):
    Notification.objects.filter(read=False, **about).update(read=True)


# Friends


def open_friendship(a, b):
    """The pending or accepted friendship between two people, either way round, or None."""
    return Friendship.objects.filter(
        Q(from_user=a, to_user=b) | Q(from_user=b, to_user=a),
        status__in=[Friendship.Status.PENDING, Friendship.Status.ACCEPTED],
    ).first()


def friend_ids(user):
    pairs = Friendship.objects.filter(Q(from_user=user) | Q(to_user=user), status=Friendship.Status.ACCEPTED)
    return {f.to_user_id if f.from_user_id == user.pk else f.from_user_id for f in pairs}


def speaks_for(user, person):
    """Whether this user can act for that person: it's them, or they're the youth's parent."""
    return user == person or user in answerers(person)


def friendship_for_viewer(viewer, person):
    """What a person's page shows the viewer about being friends: None, or the friendship and its direction."""
    if not viewer.is_authenticated or viewer == person:
        return None
    found = open_friendship(viewer, person)
    if found is None:
        return None
    return {'id': found.id, 'status': found.status, 'sentByYou': found.from_user_id == viewer.pk}


@api_view(['GET', 'POST'])
def friends(request):
    """GET: your friends, and friend requests you've sent that are still waiting.
    POST {username} or {userId}: ask someone to be friends. A youth's request first goes to their parent."""
    me = request.user
    if request.method == 'GET':
        mine = Friendship.objects.filter(Q(from_user=me) | Q(to_user=me)).select_related('from_user', 'to_user')
        accepted = mine.filter(status=Friendship.Status.ACCEPTED)
        return Response({
            'friends': sorted(
                ({'friendshipId': f.id} | (f.to_json()['to'] if f.from_user_id == me.pk else f.to_json()['from']) for f in accepted),
                key=lambda u: (u['firstName'].lower(), u['lastName'].lower()),
            ),
            'sent': [f.to_json() for f in mine.filter(from_user=me, status=Friendship.Status.PENDING)],
        })

    username = str(request.data.get('username') or '').strip().lower()
    query = User.objects.filter(username=username) if username else User.objects.filter(pk=parse_id(request.data.get('userId')))
    them = query.filter(is_active=True).first()
    if them is None:
        return error('No one has that username.', status.HTTP_404_NOT_FOUND)
    if them == me:
        return error("You can't be friends with yourself.")
    if them.type == User.Type.YOUTH and not parents_of(them):
        return error(f"{first_name(them)} can't get friend requests until a parent joins Shot Tracker.")
    youth = me.type == User.Type.YOUTH
    my_parents = parents_of(me) if youth else []
    if youth and not my_parents:
        return error('Ask a parent to join Shot Tracker first. They approve your friend requests.')
    with transaction.atomic():
        found = open_friendship(me, them)
        if found is not None:
            return error(
                f"You're already friends with {first_name(them)}." if found.status == Friendship.Status.ACCEPTED
                else f'There is already a friend request between you and {first_name(them)}.',
                status.HTTP_409_CONFLICT,
            )
        try:
            friendship = Friendship.objects.create(from_user=me, to_user=them, from_approved=not youth)
        except IntegrityError:
            return error(f'There is already a friend request between you and {first_name(them)}.', status.HTTP_409_CONFLICT)
        if youth:
            notify(my_parents, Notification.Kind.FRIEND_APPROVAL, friendship=friendship)
        else:
            notify(answerers(them), Notification.Kind.FRIEND_REQUEST, friendship=friendship)
    return Response(friendship.to_json(), status=status.HTTP_201_CREATED)


@api_view(['POST', 'DELETE'])
def friendship(request, friendship_id):
    """POST {answer: "accept" or "deny"} answers the request's next step: a parent approving their youth's
    request, or the person asked (or their parent) accepting it. DELETE takes back a request, or unfriends."""
    me = request.user
    with transaction.atomic():
        found = Friendship.objects.select_for_update().select_related('from_user', 'to_user').filter(pk=friendship_id).first()
        if found is None or not (speaks_for(me, found.from_user) or speaks_for(me, found.to_user)):
            return error('No such friend request.', status.HTTP_404_NOT_FOUND)

        if request.method == 'DELETE':
            if found.status == Friendship.Status.ACCEPTED:
                found.status = Friendship.Status.ENDED
            elif found.status == Friendship.Status.PENDING and speaks_for(me, found.from_user):
                found.status = Friendship.Status.CANCELED
                Notification.objects.filter(friendship=found).exclude(kind=Notification.Kind.FRIEND_ACCEPTED).delete()
            else:
                return error('This friend request was already answered.', status.HTTP_409_CONFLICT)
            found.answered_at = timezone.now()
            found.save()
            return Response(found.to_json())

        answer = request.data.get('answer')
        if answer not in ('accept', 'deny'):
            return error('answer must be accept or deny.')
        if found.status != Friendship.Status.PENDING:
            return error(f'This friend request was already {found.status}.', status.HTTP_409_CONFLICT)
        if not found.from_approved:
            # A parent deciding whether their youth's request goes out.
            if me not in parents_of(found.from_user):
                return error("Only the child's parent can approve this.", status.HTTP_403_FORBIDDEN)
            mark_answered(friendship=found, kind=Notification.Kind.FRIEND_APPROVAL)
            if answer == 'accept':
                found.from_approved = True
                found.save()
                notify(answerers(found.to_user), Notification.Kind.FRIEND_REQUEST, friendship=found)
                return Response(found.to_json())
        elif me not in answerers(found.to_user):
            return error('Only the person asked, or their parent, can answer this.', status.HTTP_403_FORBIDDEN)
        else:
            mark_answered(friendship=found, kind=Notification.Kind.FRIEND_REQUEST)
        found.status = Friendship.Status.ACCEPTED if answer == 'accept' else Friendship.Status.DENIED
        found.answered_at = timezone.now()
        found.save()
        if found.status == Friendship.Status.ACCEPTED:
            notify(answerers(found.from_user), Notification.Kind.FRIEND_ACCEPTED, friendship=found)
    return Response(found.to_json())


# Photos and videos


def kind_of(head):
    """('photo' or 'video', content type) from a file's first bytes, or None if it isn't one we take."""
    if head.startswith(b'\xff\xd8\xff'):
        return 'photo', 'image/jpeg'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'photo', 'image/png'
    if head.startswith(b'GIF8'):
        return 'photo', 'image/gif'
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'photo', 'image/webp'
    if head[4:8] == b'ftyp':
        return 'video', 'video/quicktime' if head[8:10] == b'qt' else 'video/mp4'
    if head.startswith(b'\x1a\x45\xdf\xa3'):
        return 'video', 'video/webm'
    return None


def taggable(user):
    """Who this user can tag: themselves, their children, youth players they coach, and their friends."""
    managed = Link.objects.filter(manager=user, deleted=False, member__type=User.Type.YOUTH).values_list('member_id', flat=True)
    ids = {user.pk, *managed, *friend_ids(user)}
    return User.objects.filter(pk__in=ids, is_active=True).order_by('first_name', 'last_name')


def add_tag(media, person, tagger):
    """Tags someone. Raises ValueError. Tags are accepted right away when the tagger answers for them, like a
    parent tagging their own child; otherwise whoever answers for them gets a notification."""
    if not taggable(tagger).filter(pk=person.pk).exists():
        raise ValueError('You can only tag yourself, your children, players you coach, and your friends.')
    who = answerers(person)
    if not who:
        raise ValueError(f"{first_name(person)} can't be tagged until a parent joins Shot Tracker to approve tags.")
    if MediaTag.objects.filter(media=media, person=person).exists():
        raise ValueError(f'{first_name(person)} is already tagged.')
    tag = MediaTag(media=media, person=person, tagged_by=tagger)
    if tagger in who:
        tag.status, tag.answered_by, tag.answered_at = MediaTag.Status.ACCEPTED, tagger, timezone.now()
    tag.save()
    if tag.status == MediaTag.Status.PENDING:
        notify(who, Notification.Kind.MEDIA_TAG, media_tag=tag)
    return tag


def tag_ids_from(value):
    """User ids from a JSON list, or a comma-separated string as sent with a file upload."""
    if isinstance(value, str):
        value = [part for part in value.split(',') if part.strip()]
        value = [int(part) if part.strip().isdigit() else None for part in value]
    if not isinstance(value, list):
        return None
    ids = [parse_id(v) for v in value]
    return None if None in ids else list(dict.fromkeys(ids))


def media_json(media):
    return media.to_json(tags=list(media.tags.select_related('person', 'tagged_by')))


@api_view(['GET', 'POST'])
@parser_classes([MultiPartParser, JSONParser])
def media_list(request):
    """GET: {uploads}, what you uploaded, and {tagged}, what you and your children are tagged in (accepted tags).
    POST multipart {file, caption, tags}: uploads a photo or video. tags is user ids, comma-separated."""
    me = request.user
    if request.method == 'GET':
        uploads = Media.objects.filter(uploaded_by=me, deleted=False).select_related('uploaded_by')
        family = [me.pk, *Link.objects.filter(manager=me, role=Link.Role.PARENT, deleted=False).values_list('member_id', flat=True)]
        tagged = (
            Media.objects.filter(tags__person__in=family, tags__status=MediaTag.Status.ACCEPTED, deleted=False, hidden=False)
            .exclude(uploaded_by=me).select_related('uploaded_by').distinct()
        )
        return Response({'uploads': [media_json(m) for m in uploads], 'tagged': [media_json(m) for m in tagged]})

    upload = request.FILES.get('file')
    if upload is None:
        return error('Choose a photo or video.')
    head = upload.read(16)
    upload.seek(0)
    found = kind_of(head)
    if found is None:
        return error('Upload a JPEG, PNG, GIF, or WebP photo, or an MP4, MOV, or WebM video.')
    kind, content_type = found
    limit = MAX_PHOTO_BYTES if kind == 'photo' else MAX_VIDEO_BYTES
    if upload.size > limit:
        return error(f'That {kind} is too big. The limit is {limit // (1024 * 1024)} MB.')
    ids = tag_ids_from(request.data.get('tags') or [])
    if ids is None or len(ids) > MAX_TAGS:
        return error(f'Tag up to {MAX_TAGS} people.')
    people = {u.pk: u for u in User.objects.filter(pk__in=ids)}
    if len(people) != len(ids):
        return error('Someone you tagged no longer has an account.')
    with transaction.atomic():
        media = Media.objects.create(
            uploaded_by=me, kind=kind, file=upload, content_type=content_type, size=upload.size,
            caption=str(request.data.get('caption') or '').strip()[:500],
        )
        try:
            for pk in ids:
                add_tag(media, people[pk], me)
        except ValueError as e:
            # Nothing is saved, so the file isn't kept either.
            transaction.set_rollback(True)
            media.file.delete(save=False)
            return error(str(e))
    return Response(media_json(media), status=status.HTTP_201_CREATED)


@api_view(['GET'])
def media_taggable(request):
    """Who you can tag."""
    return Response([
        {'id': u.id, 'name': u.full_name or 'No name', 'isYou': u == request.user}
        for u in taggable(request.user)
    ])


@api_view(['DELETE'])
def media_item(request, media_id):
    """Deletes your upload. It stops showing, but the file is kept."""
    found = Media.objects.filter(pk=media_id, uploaded_by=request.user, deleted=False).first()
    if found is None:
        return error('No such photo or video.', status.HTTP_404_NOT_FOUND)
    found.deleted = True
    found.deleted_at = timezone.now()
    found.save()
    # Nobody needs to answer tags on it anymore.
    mark_answered(media_tag__media=found)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET'])
@permission_classes([AllowAny])
def media_file(request, media_id):
    """The file itself. Anyone can see it unless it's deleted or hidden after a report. From cloud storage this
    redirects to a link that expires in an hour, so a deleted file's old links stop working."""
    found = Media.objects.filter(pk=media_id, deleted=False, hidden=False).first()
    if found is None:
        return error('No such photo or video.', status.HTTP_404_NOT_FOUND)
    try:
        path = found.file.path
    except NotImplementedError:  # cloud storage has links, not paths on this server
        return HttpResponseRedirect(found.file.url)
    try:
        return FileResponse(open(path, 'rb'), content_type=found.content_type)
    except FileNotFoundError:
        return error('No such photo or video.', status.HTTP_404_NOT_FOUND)


@api_view(['POST'])
def media_tags(request, media_id):
    """POST {userId}: the uploader tags someone else in it."""
    found = Media.objects.filter(pk=media_id, uploaded_by=request.user, deleted=False).first()
    if found is None:
        return error('No such photo or video.', status.HTTP_404_NOT_FOUND)
    person = User.objects.filter(pk=parse_id(request.data.get('userId'))).first()
    if person is None:
        return error('No such person.', status.HTTP_404_NOT_FOUND)
    try:
        with transaction.atomic():
            add_tag(found, person, request.user)
    except ValueError as e:
        return error(str(e))
    return Response(media_json(found), status=status.HTTP_201_CREATED)


@api_view(['POST', 'DELETE'])
def media_tag(request, tag_id):
    """POST {answer: "accept" or "decline"}: the person tagged, or a youth's parent, answers. DELETE: the uploader,
    the person tagged, or a youth's parent removes the tag."""
    with transaction.atomic():
        tag = MediaTag.objects.select_for_update().select_related('media', 'person').filter(pk=tag_id).first()
        if tag is None or tag.media.deleted:
            return error('No such tag.', status.HTTP_404_NOT_FOUND)
        answers_for = request.user in answerers(tag.person) or request.user == tag.person
        if request.method == 'DELETE':
            if not (answers_for or request.user.pk == tag.media.uploaded_by_id):
                return error('No such tag.', status.HTTP_404_NOT_FOUND)
            mark_answered(media_tag=tag)
            Notification.objects.filter(media_tag=tag).delete()
            tag.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        if request.user not in answerers(tag.person):
            return error('Only the person tagged, or their parent, can answer this.', status.HTTP_403_FORBIDDEN)
        answer = request.data.get('answer')
        if answer not in ('accept', 'decline'):
            return error('answer must be accept or decline.')
        tag.status = MediaTag.Status.ACCEPTED if answer == 'accept' else MediaTag.Status.DECLINED
        tag.answered_by = request.user
        tag.answered_at = timezone.now()
        tag.save()
        mark_answered(media_tag=tag)
    return Response(tag.to_json())


@api_view(['POST'])
def media_report(request, media_id):
    """POST {reason}: reports a photo or video as abuse. It's hidden from everyone until an admin reviews it."""
    with transaction.atomic():
        found = Media.objects.select_for_update().filter(pk=media_id, deleted=False).first()
        if found is None:
            return error('No such photo or video.', status.HTTP_404_NOT_FOUND)
        AbuseReport.objects.create(media=found, reported_by=request.user, reason=str(request.data.get('reason') or '').strip()[:2000])
        found.hidden = True
        found.save()
    return Response({'detail': "Thanks for telling us. It's hidden while we review it."}, status=status.HTTP_201_CREATED)
