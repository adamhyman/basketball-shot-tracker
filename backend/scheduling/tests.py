from datetime import date

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from accounts.models import User

from .holidays import HOLIDAYS, days_off, easter, holiday_dates, orthodox_easter, rosh_hashana


class HolidayDateTests(SimpleTestCase):
    def test_easter(self):
        known = {2019: (4, 21), 2024: (3, 31), 2025: (4, 20), 2026: (4, 5), 2027: (3, 28), 2038: (4, 25)}
        for year, (month, day) in known.items():
            self.assertEqual(easter(year), date(year, month, day), year)

    def test_holidays_around_easter(self):
        self.assertEqual(holiday_dates('good_friday', 2026), [date(2026, 4, 3)])
        self.assertEqual(holiday_dates('pentecost', 2026), [date(2026, 5, 24)])
        self.assertEqual(holiday_dates('pentecost', 2025), [date(2025, 6, 8)])
        known = {2023: (4, 16), 2024: (5, 5), 2025: (4, 20), 2026: (4, 12), 2027: (5, 2), 2028: (4, 16), 2029: (4, 8)}
        for year, (month, day) in known.items():
            self.assertEqual(orthodox_easter(year), date(year, month, day), year)
        self.assertEqual(holiday_dates('orthodox_good_friday', 2024), [date(2024, 5, 3)])

    def test_rosh_hashana_and_yom_kippur(self):
        known = {2019: (9, 30), 2023: (9, 16), 2024: (10, 3), 2025: (9, 23), 2026: (9, 12), 2027: (10, 2)}
        for year, (month, day) in known.items():
            self.assertEqual(rosh_hashana(year), date(year, month, day), year)
        self.assertEqual(holiday_dates('rosh_hashana', 2026), [date(2026, 9, 12), date(2026, 9, 13)])
        self.assertEqual(holiday_dates('yom_kippur', 2026), [date(2026, 9, 21)])
        self.assertEqual(holiday_dates('yom_kippur', 2024), [date(2024, 10, 12)])

    def test_passover_shavuot_and_sukkot(self):
        d = lambda *days: [date.fromisoformat(x) for x in days]
        self.assertEqual(holiday_dates('passover', 2025), d('2025-04-13', '2025-04-14', '2025-04-19', '2025-04-20'))
        self.assertEqual(holiday_dates('passover_chol_hamoed', 2025), d('2025-04-15', '2025-04-16', '2025-04-17', '2025-04-18'))
        self.assertEqual(holiday_dates('passover', 2024)[0], date(2024, 4, 23))
        # Purim is in Adar II in a leap year, like 2024.
        self.assertEqual(holiday_dates('purim', 2024), [date(2024, 3, 24)])
        self.assertEqual(holiday_dates('purim', 2025), [date(2025, 3, 14)])
        self.assertEqual(holiday_dates('purim', 2026), [date(2026, 3, 3)])
        self.assertEqual(holiday_dates('purim', 2027), [date(2027, 3, 23)])
        self.assertEqual(holiday_dates('passover', 2026)[0], date(2026, 4, 2))
        self.assertEqual(holiday_dates('shavuot', 2024), d('2024-06-12', '2024-06-13'))
        self.assertEqual(holiday_dates('shavuot', 2025), d('2025-06-02', '2025-06-03'))
        # Sukkot's Yom Tov includes Shemini Atzeret and Simchat Torah.
        self.assertEqual(holiday_dates('sukkot', 2024), d('2024-10-17', '2024-10-18', '2024-10-24', '2024-10-25'))
        self.assertEqual(holiday_dates('sukkot_chol_hamoed', 2024), d('2024-10-19', '2024-10-20', '2024-10-21', '2024-10-22', '2024-10-23'))

    def test_holidays_on_set_weekdays(self):
        self.assertEqual(holiday_dates('mothers_day', 2026), [date(2026, 5, 10)])
        self.assertEqual(holiday_dates('fathers_day', 2026), [date(2026, 6, 21)])
        self.assertEqual(holiday_dates('memorial_day', 2026), [date(2026, 5, 25)])
        self.assertEqual(holiday_dates('mlk_day', 2027), [date(2027, 1, 18)])
        self.assertEqual(holiday_dates('thanksgiving', 2026), [date(2026, 11, 26)])
        self.assertEqual(holiday_dates('black_friday', 2026), [date(2026, 11, 27)])

    def test_fixed_holidays_on_weekends_also_take_the_observed_day(self):
        self.assertEqual(holiday_dates('independence_day', 2026), [date(2026, 7, 3), date(2026, 7, 4)])
        self.assertEqual(holiday_dates('christmas', 2022), [date(2022, 12, 25), date(2022, 12, 26)])
        self.assertEqual(holiday_dates('christmas', 2025), [date(2025, 12, 25)])
        # New Year's Day 2028 is a Saturday, so the day off is in 2027.
        self.assertEqual(days_off(['new_years_day'], date(2027, 12, 1), date(2027, 12, 31)), {date(2027, 12, 31): "New Year's Day"})

    def test_every_listed_holiday(self):
        groups = [group for _, group, _ in HOLIDAYS.values()]
        self.assertEqual((groups.count('public'), groups.count('federal'), groups.count('other')), (6, 5, 21))
        self.assertEqual(HOLIDAYS['presidents_day'][0], "Washington's Birthday")
        for key in ['easter', 'easter_monday', 'mothers_day', 'fathers_day', 'black_friday', 'christmas_eve', 'new_years_eve',
                    'orthodox_christmas', 'armenian_christmas', 'rosh_hashana', 'yom_kippur']:
            self.assertIn(key, HOLIDAYS)
        self.assertEqual(holiday_dates('orthodox_christmas', 2027), [date(2027, 1, 7)])
        self.assertEqual(holiday_dates('armenian_christmas', 2027), [date(2027, 1, 6)])
        self.assertEqual(holiday_dates('easter_monday', 2026), [date(2026, 4, 6)])
        self.assertEqual(holiday_dates('easter_monday', 2024), [date(2024, 4, 1)])


class AvailabilityTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', type='coach')
        self.client = APIClient()
        self.client.force_authenticate(self.coach)

    def put(self, **body):
        return self.client.put('/api/availability/', body, format='json')

    def week_of(self, start='2026-12-21', days=7):
        res = self.client.get(f'/api/availability/calendar/?start={start}&days={days}')
        self.assertEqual(res.status_code, 200, res.data)
        return {d['date']: d for d in res.data['days']}

    def test_weekly_hours_repeat_every_week(self):
        # Mondays 3-6 PM, with overlapping and unsorted times merged.
        res = self.put(weekly={'0': [[1020, 1080], [900, 1050]], '2': [[540, 600]]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['weekly'], {'0': [[900, 1080]], '2': [[540, 600]]})
        days = self.week_of('2026-11-30', 14)
        self.assertEqual(days['2026-11-30']['ranges'], [[900, 1080]])
        self.assertEqual(days['2026-12-07']['ranges'], [[900, 1080]])
        self.assertEqual(days['2026-12-09']['ranges'], [[540, 600]])
        self.assertEqual(days['2026-12-01']['ranges'], [])

    def test_bad_times_are_refused(self):
        for weekly in [{'0': [[600, 540]]}, {'0': [[0, 1500]]}, {'0': [[541, 600]]}, {'7': [[540, 600]]}, {'0': 'mornings'}]:
            self.assertEqual(self.put(weekly=weekly).status_code, 400, weekly)
        self.assertEqual(self.put(daysOff=['groundhog_day']).status_code, 400)
        self.assertEqual(self.put(timezone='Mars/Olympus').status_code, 400)

    def test_holidays_off(self):
        everyday = {str(d): [[540, 1020]] for d in range(7)}
        self.put(weekly=everyday, daysOff=['christmas_eve', 'christmas'], timezone='America/New_York')
        days = self.week_of()
        self.assertEqual(days['2026-12-24'], {'date': '2026-12-24', 'ranges': [], 'holiday': 'Christmas Eve', 'override': False, 'events': []})
        self.assertEqual(days['2026-12-25']['holiday'], 'Christmas Day')
        self.assertEqual(days['2026-12-26']['ranges'], [[540, 1020]])
        self.assertEqual(self.client.get('/api/availability/').data['timezone'], 'America/New_York')

    def test_a_date_can_add_or_remove_time(self):
        self.put(weekly={'0': [[900, 1080]]}, daysOff=['christmas_eve'])
        # Extra time on a Tuesday, a Monday off, and working on Christmas Eve after all.
        self.client.put('/api/availability/dates/2026-12-22/', {'ranges': [[600, 660]]}, format='json')
        self.client.put('/api/availability/dates/2026-12-21/', {'ranges': []}, format='json')
        res = self.client.put('/api/availability/dates/2026-12-24/', {'ranges': [[540, 720]]}, format='json')
        self.assertEqual(res.data, {'date': '2026-12-24', 'ranges': [[540, 720]], 'holiday': 'Christmas Eve', 'override': True, 'events': []})
        days = self.week_of(days=8)
        self.assertEqual(days['2026-12-22']['ranges'], [[600, 660]])
        self.assertEqual(days['2026-12-21']['ranges'], [])
        self.assertEqual(days['2026-12-24']['ranges'], [[540, 720]])
        self.assertEqual(days['2026-12-28']['ranges'], [[900, 1080]])

        # Going back to the usual hours.
        res = self.client.delete('/api/availability/dates/2026-12-21/')
        self.assertEqual(res.data['ranges'], [[900, 1080]])
        self.assertFalse(res.data['override'])

    def test_only_coaches(self):
        parent = User.objects.create_user('parent@example.com', 'pw-12345678', type='parent')
        client = APIClient()
        client.force_authenticate(parent)
        self.assertEqual(client.get('/api/availability/').status_code, 403)
        self.assertEqual(APIClient().get('/api/availability/').status_code, 401)

    def test_holiday_list_has_this_years_dates(self):
        res = self.client.get('/api/availability/holidays/?year=2026')
        easter_row = next(h for h in res.data if h['key'] == 'easter')
        self.assertEqual(easter_row, {'key': 'easter', 'name': 'Easter', 'group': 'other', 'dates': ['2026-04-05'], 'partOf': None})
        self.assertEqual(self.client.get('/api/availability/holidays/?year=soon').status_code, 400)

    def test_calendar_needs_a_start_and_a_short_range(self):
        self.assertEqual(self.client.get('/api/availability/calendar/').status_code, 400)
        self.assertEqual(self.client.get('/api/availability/calendar/?start=2026-12-01&days=400').status_code, 400)
        self.assertEqual(self.client.put('/api/availability/dates/someday/', {'ranges': []}, format='json').status_code, 400)


class LocationAndEventTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', type='coach')
        self.client = APIClient()
        self.client.force_authenticate(self.coach)
        self.park = self.add_location('Roxbury Park', '471 S Roxbury Dr')
        self.gym = self.add_location('Lincoln Gym')

    def add_location(self, name, address=''):
        res = self.client.post('/api/locations/', {'name': name, 'address': address}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return res.data['id']

    def add_event(self, expect=201, **fields):
        body = {'title': 'Basketball Skills Clinic', 'date': '2026-12-22', 'start': 840, 'end': 960,
                'locationId': self.park} | fields
        res = self.client.post('/api/events/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def day(self, iso):
        return self.client.get(f'/api/availability/calendar/?start={iso}&days=1').data['days'][0]

    def test_locations(self):
        res = self.client.get('/api/locations/')
        self.assertEqual([l['name'] for l in res.data], ['Lincoln Gym', 'Roxbury Park'])
        self.assertEqual(res.data[1]['address'], '471 S Roxbury Dr')
        res = self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln HS Gym'}, format='json')
        self.assertEqual(res.data['name'], 'Lincoln HS Gym')
        self.assertEqual(self.client.post('/api/locations/', {'name': ' '}, format='json').status_code, 400)

    def test_availability_can_be_at_a_location(self):
        # Tuesdays: 9-12 at the park, 1-3 at the gym, 3-5 anywhere.
        weekly = {'1': [[540, 720, self.park], [780, 900, self.gym], [900, 1020]]}
        res = self.client.put('/api/availability/', {'weekly': weekly}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.day('2026-12-15')['ranges'], [[540, 720, self.park], [780, 900, self.gym], [900, 1020]])

    def test_times_at_different_locations_cant_overlap(self):
        weekly = {'1': [[540, 720, self.park], [660, 780, self.gym]]}
        res = self.client.put('/api/availability/', {'weekly': weekly}, format='json')
        self.assertEqual(res.status_code, 400)
        # Back to back is fine, and the same place merges.
        weekly = {'1': [[540, 720, self.park], [720, 780, self.gym], [780, 840, self.gym]]}
        res = self.client.put('/api/availability/', {'weekly': weekly}, format='json')
        self.assertEqual(res.data['weekly'], {'1': [[540, 720, self.park], [720, 840, self.gym]]})

    def test_only_your_own_locations(self):
        other = User.objects.create_user('other@example.com', 'pw-12345678', type='coach')
        theirs = APIClient()
        theirs.force_authenticate(other)
        res = theirs.put('/api/availability/', {'weekly': {'1': [[540, 720, self.park]]}}, format='json')
        self.assertEqual(res.data['error'], 'Unknown location.')
        res = theirs.post('/api/events/', {'title': 'X', 'date': '2026-12-22', 'start': 840, 'end': 960, 'locationId': self.park}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(theirs.delete(f'/api/locations/{self.park}/').status_code, 404)

    def test_event_takes_its_time_out_of_availability(self):
        self.client.put('/api/availability/', {'weekly': {'1': [[540, 1080, self.park]]}}, format='json')
        event = self.add_event(description='Ages 10-14')
        self.assertEqual(event['locationName'], 'Roxbury Park')
        self.assertEqual((event['start'], event['end']), (840, 960))
        day = self.day('2026-12-22')
        self.assertEqual(day['ranges'], [[540, 840, self.park], [960, 1080, self.park]])
        self.assertEqual([e['title'] for e in day['events']], ['Basketball Skills Clinic'])

    def test_edit_and_delete_events(self):
        event = self.add_event()
        res = self.client.put(f'/api/events/{event["id"]}/', {'title': 'Shooting Clinic', 'date': '2026-12-23', 'start': 600, 'end': 720, 'locationId': self.gym}, format='json')
        self.assertEqual((res.data['title'], res.data['date'], res.data['locationName']), ('Shooting Clinic', '2026-12-23', 'Lincoln Gym'))
        res = self.client.get('/api/events/?start=2026-12-01&end=2026-12-31')
        self.assertEqual([e['title'] for e in res.data], ['Shooting Clinic'])
        self.assertEqual(self.client.delete(f'/api/events/{event["id"]}/').status_code, 204)
        self.assertEqual(self.client.get('/api/events/?start=2026-12-01&end=2026-12-31').data, [])

    def test_bad_events_are_refused(self):
        for fields in [{'title': ''}, {'date': 'tomorrow'}, {'start': 960, 'end': 840}, {'start': 845},
                       {'locationId': None}, {'locationId': 99999}, {'end': 1500}]:
            self.add_event(expect=400, **fields)

    def test_removing_a_location_keeps_its_events_but_not_its_availability(self):
        self.client.put('/api/availability/', {'weekly': {'1': [[540, 720, self.park], [780, 900, self.gym]]}}, format='json')
        self.client.put('/api/availability/dates/2099-01-06/', {'ranges': [[600, 660, self.park]]}, format='json')
        event = self.add_event()
        self.assertEqual(self.client.delete(f'/api/locations/{self.park}/').status_code, 204)

        self.assertEqual([l['name'] for l in self.client.get('/api/locations/').data], ['Lincoln Gym'])
        self.assertEqual(len(self.client.get('/api/locations/?all=1').data), 2)
        self.assertEqual(self.client.get('/api/availability/').data['weekly'], {'1': [[780, 900, self.gym]]})
        self.assertEqual(self.day('2099-01-06')['ranges'], [])
        self.assertEqual(self.client.get('/api/events/?start=2026-12-22&end=2026-12-22').data[0]['locationName'], 'Roxbury Park')
        # New events can't use it.
        self.add_event(expect=400)
        self.assertEqual(event['locationId'], self.park)


class CholHaMoedTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', type='coach')
        self.client = APIClient()
        self.client.force_authenticate(self.coach)
        self.client.put('/api/availability/', {'weekly': {str(d): [[540, 1020]] for d in range(7)}}, format='json')

    def off(self, *keys):
        res = self.client.put('/api/availability/', {'daysOff': list(keys)}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data['daysOff']

    def available(self, iso):
        return bool(self.client.get(f'/api/availability/calendar/?start={iso}&days=1').data['days'][0]['ranges'])

    def test_yom_tov_only_or_with_chol_hamoed(self):
        self.off('passover')
        self.assertFalse(self.available('2025-04-13'))
        self.assertTrue(self.available('2025-04-15'))
        self.off('passover', 'passover_chol_hamoed')
        self.assertFalse(self.available('2025-04-15'))

    def test_chol_hamoed_only_goes_with_its_festival(self):
        self.assertEqual(self.off('passover_chol_hamoed', 'sukkot_chol_hamoed', 'sukkot'), ['sukkot', 'sukkot_chol_hamoed'])

    def test_holiday_list_says_what_chol_hamoed_goes_with(self):
        res = {h['key']: h for h in self.client.get('/api/availability/holidays/?year=2025').data}
        self.assertEqual(res['passover_chol_hamoed']['partOf'], 'passover')
        self.assertEqual(res['sukkot_chol_hamoed']['partOf'], 'sukkot')
        self.assertIsNone(res['passover']['partOf'])
