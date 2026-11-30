"""Coaches' schedules: locations, weekly hours, holidays off, changes for single dates, and events."""

from datetime import date, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import User

from .availability import (
    check_times,
    calendar,
    is_int,
    normalize_days_off,
    normalize_ranges,
    normalize_weekly,
    settings_for,
    without_location,
)
from .holidays import HOLIDAYS, PART_OF, holiday_dates
from .models import CoachEvent, CoachLocation, DateOverride

MAX_CALENDAR_DAYS = 93


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def coaches_only(view):
    def wrapped(request, *args, **kwargs):
        if request.user.type != User.Type.COACH:
            return error('Only coaches have availability.', status.HTTP_403_FORBIDDEN)
        return view(request, *args, **kwargs)

    return wrapped


def parse_date(value):
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def location_ids(coach):
    """The coach's locations that availability and events can use."""
    return frozenset(CoachLocation.objects.filter(coach=coach, archived=False).values_list('id', flat=True))


def settings_json(settings):
    return {'timezone': settings.timezone, 'weekly': settings.weekly, 'daysOff': settings.days_off}


@api_view(['GET', 'PUT'])
@coaches_only
def availability(request):
    """GET the coach's weekly hours, holidays off, and time zone. PUT any of weekly, daysOff, timezone."""
    settings = settings_for(request.user)
    if request.method == 'PUT':
        data = request.data
        try:
            if 'weekly' in data:
                settings.weekly = normalize_weekly(data['weekly'], location_ids(request.user))
            if 'daysOff' in data:
                settings.days_off = normalize_days_off(data['daysOff'])
        except ValueError as e:
            return error(str(e))
        if 'timezone' in data:
            try:
                ZoneInfo(str(data['timezone']))
            except (ZoneInfoNotFoundError, ValueError):
                return error('Unknown time zone.')
            settings.timezone = data['timezone']
        settings.save()
    return Response(settings_json(settings))


@api_view(['GET'])
@coaches_only
def availability_calendar(request):
    """?start=YYYY-MM-DD&days=N: when the coach is available on each date."""
    start = parse_date(request.query_params.get('start'))
    try:
        days = int(request.query_params.get('days', 42))
    except ValueError:
        days = 0
    if start is None or not 1 <= days <= MAX_CALENDAR_DAYS:
        return error(f'Send start=YYYY-MM-DD and days from 1 to {MAX_CALENDAR_DAYS}.')
    return Response({'timezone': settings_for(request.user).timezone, 'days': calendar(request.user, start, days)})


@api_view(['PUT', 'DELETE'])
@coaches_only
def availability_date(request, day):
    """PUT {ranges} sets the coach's hours on this date ([] for unavailable). DELETE goes back to the usual hours."""
    day = parse_date(day)
    if day is None:
        return error('Use a date like 2026-12-24.')
    if request.method == 'DELETE':
        DateOverride.objects.filter(coach=request.user, date=day).delete()
    else:
        try:
            ranges = normalize_ranges(request.data.get('ranges'), location_ids(request.user))
        except ValueError as e:
            return error(str(e))
        DateOverride.objects.update_or_create(coach=request.user, date=day, defaults={'ranges': ranges})
    return Response(calendar(request.user, day, 1)[0])


@api_view(['GET'])
def holidays(request):
    """?year=YYYY: the holidays a coach can take off, with their dates that year. partOf names the festival
    an option goes with, like Chol HaMoed with Passover."""
    try:
        year = int(request.query_params.get('year', date.today().year))
    except ValueError:
        year = 0
    if not 1900 <= year <= 2200:
        return error('Send a year from 1900 to 2200.')
    return Response([
        {
            'key': key,
            'name': name,
            'group': group,
            'dates': [d.isoformat() for d in holiday_dates(key, year)],
            'partOf': PART_OF.get(key),
        }
        for key, (name, group, _) in HOLIDAYS.items()
    ])


def text_field(data, field, max_length, required=False):
    value = data.get(field)
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise ValueError(f'{field} must be text.')
    value = value.strip()
    if required and not value:
        raise ValueError(f'Enter a {field}.')
    if len(value) > max_length:
        raise ValueError(f'Keep the {field} under {max_length} characters.')
    return value


@api_view(['GET', 'POST'])
@coaches_only
def locations(request):
    """GET the coach's locations (?all=1 includes removed ones). POST {name, address} adds one."""
    if request.method == 'POST':
        try:
            name = text_field(request.data, 'name', 100, required=True)
            address = text_field(request.data, 'address', 200)
        except ValueError as e:
            return error(str(e))
        location = CoachLocation.objects.create(coach=request.user, name=name, address=address)
        return Response(location.to_json(), status=status.HTTP_201_CREATED)
    found = CoachLocation.objects.filter(coach=request.user).order_by('name')
    if request.query_params.get('all') != '1':
        found = found.filter(archived=False)
    return Response([location.to_json() for location in found])


@api_view(['PUT', 'DELETE'])
@coaches_only
def location(request, location_id):
    """PUT {name, address} renames a location. DELETE removes it: events there keep it, but availability
    there is taken off the schedule."""
    found = CoachLocation.objects.filter(coach=request.user, pk=location_id, archived=False).first()
    if found is None:
        return error('No such location.', status.HTTP_404_NOT_FOUND)
    if request.method == 'PUT':
        try:
            found.name = text_field(request.data, 'name', 100, required=True)
            found.address = text_field(request.data, 'address', 200)
        except ValueError as e:
            return error(str(e))
        found.save()
        return Response(found.to_json())
    with transaction.atomic():
        found.archived = True
        found.save()
        settings = settings_for(request.user)
        if settings.pk:
            weekly = {day: without_location(ranges, found.pk) for day, ranges in settings.weekly.items()}
            settings.weekly = {day: ranges for day, ranges in weekly.items() if ranges}
            settings.save()
        for override in DateOverride.objects.filter(coach=request.user, date__gte=date.today()):
            override.ranges = without_location(override.ranges, found.pk)
            override.save()
    return Response(status=status.HTTP_204_NO_CONTENT)


def event_fields(request, data):
    """Model fields for an event from the API's names. Raises ValueError."""
    title = text_field(data, 'title', 120, required=True)
    description = text_field(data, 'description', 2000)
    day = parse_date(data.get('date'))
    if day is None:
        raise ValueError('Enter a date like 2026-12-24.')
    start, end = data.get('start'), data.get('end')
    if not is_int(start) or not is_int(end):
        raise ValueError('Enter a start and end time.')
    check_times(start, end)
    location_id = data.get('locationId')
    found = CoachLocation.objects.filter(coach=request.user, pk=location_id if is_int(location_id) else 0, archived=False).first()
    if found is None:
        raise ValueError('Choose one of your locations.')
    return {'title': title, 'description': description, 'date': day, 'start': start, 'end': end, 'location': found}


@api_view(['GET', 'POST'])
@coaches_only
def events(request):
    """GET ?start=YYYY-MM-DD&end=YYYY-MM-DD (default: the next year). POST {title, description, date, start,
    end, locationId} adds an event; start and end are minutes after midnight."""
    if request.method == 'POST':
        try:
            fields = event_fields(request, request.data)
        except ValueError as e:
            return error(str(e))
        event = CoachEvent.objects.create(coach=request.user, **fields)
        return Response(event.to_json(), status=status.HTTP_201_CREATED)
    start = parse_date(request.query_params.get('start')) or date.today()
    end = parse_date(request.query_params.get('end')) or start + timedelta(days=366)
    found = CoachEvent.objects.filter(coach=request.user, date__range=(start, end)).select_related('location')
    return Response([event.to_json() for event in found])


@api_view(['PUT', 'DELETE'])
@coaches_only
def event(request, event_id):
    found = CoachEvent.objects.filter(coach=request.user, pk=event_id).select_related('location').first()
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    if request.method == 'DELETE':
        found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    try:
        fields = event_fields(request, request.data)
    except ValueError as e:
        return error(str(e))
    for name, value in fields.items():
        setattr(found, name, value)
    found.save()
    return Response(found.to_json())
