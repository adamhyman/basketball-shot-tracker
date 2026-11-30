"""Holidays a coach can take off. Each one gives the dates it blocks in a given year."""

from datetime import date, timedelta

MONDAY, THURSDAY, SUNDAY = 0, 3, 6


def nth_weekday(year, month, weekday, n):
    """The nth (1-based) weekday of a month, or the last one when n is -1."""
    if n == -1:
        last = (date(year, month + 1, 1) if month < 12 else date(year + 1, 1, 1)) - timedelta(days=1)
        return last - timedelta(days=(last.weekday() - weekday) % 7)
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def with_day_off(day):
    """A fixed-date federal holiday, plus the weekday it's observed on when it falls on a weekend."""
    if day.weekday() == 5:
        return [day - timedelta(days=1), day]
    if day.weekday() == 6:
        return [day, day + timedelta(days=1)]
    return [day]


def easter(year):
    """Western (Gregorian) Easter Sunday, by the anonymous Gregorian algorithm."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def orthodox_easter(year):
    """Eastern Orthodox Easter Sunday: worked out on the Julian calendar (Meeus's algorithm), then moved to
    the Gregorian date by the calendars' difference (13 days from 1900 to 2099)."""
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = (d + e + 114) % 31 + 1
    julian_offset = year // 100 - year // 400 - 2
    return date(year, month, day) + timedelta(days=julian_offset)


# The Hebrew calendar: days from its epoch to 1 Tishrei (Rosh HaShana), with the postponement rules.
HEBREW_EPOCH = -1373428  # the day before the Hebrew epoch, as a Gregorian ordinal (date.toordinal)


def _hebrew_leap(year):
    return (7 * year + 1) % 19 < 7


def _hebrew_new_year_day(year):
    months = 235 * ((year - 1) // 19) + 12 * ((year - 1) % 19) + (7 * ((year - 1) % 19) + 1) // 19
    parts_elapsed = 204 + 793 * (months % 1080)
    hours = 5 + 12 * months + 793 * (months // 1080) + parts_elapsed // 1080
    day = 1 + 29 * months + hours // 24
    parts = 1080 * (hours % 24) + parts_elapsed % 1080
    if (
        parts >= 19440
        or (day % 7 == 2 and parts >= 9924 and not _hebrew_leap(year))
        or (day % 7 == 1 and parts >= 16789 and _hebrew_leap(year - 1))
    ):
        day += 1
    if day % 7 in (0, 3, 5):
        day += 1
    return day


def rosh_hashana(year):
    """1 Tishrei of the Hebrew year that begins in this Gregorian year's autumn."""
    return date.fromordinal(HEBREW_EPOCH + _hebrew_new_year_day(year + 3761))


def passover(year):
    """15 Nisan, the first day of Passover. It's always 163 days before the next Rosh HaShana."""
    return rosh_hashana(year) - timedelta(days=163)


def purim(year):
    """14 Adar (Adar II in a leap year), always 30 days before Passover."""
    return passover(year) - timedelta(days=30)


def days_from(start, *offsets):
    return [start + timedelta(days=offset) for offset in offsets]


# Outside Israel: two days of Yom Tov at the start of each festival and, for Passover and Sukkot, at the end,
# with Chol HaMoed (the intermediate days) between.
def passover_yom_tov(year):
    return days_from(passover(year), 0, 1, 6, 7)  # 15, 16, 21, 22 Nisan


def passover_chol_hamoed(year):
    return days_from(passover(year), 2, 3, 4, 5)  # 17-20 Nisan


def shavuot(year):
    return days_from(passover(year), 50, 51)  # 6, 7 Sivan


def sukkot_yom_tov(year):
    # 15, 16 Tishrei, then Shemini Atzeret and Simchat Torah (22, 23 Tishrei).
    return days_from(rosh_hashana(year), 14, 15, 21, 22)


def sukkot_chol_hamoed(year):
    return days_from(rosh_hashana(year), 16, 17, 18, 19, 20)  # 17-21 Tishrei


# key: (name, group, dates in a year). Groups: 'public' (US public holidays), 'federal' (the other US federal
# holidays), and 'other'. Listed in the order the website shows them.
HOLIDAYS = {
    'new_years_day': ("New Year's Day", 'public', lambda y: with_day_off(date(y, 1, 1))),
    'memorial_day': ('Memorial Day', 'public', lambda y: [nth_weekday(y, 5, MONDAY, -1)]),
    'independence_day': ('Independence Day', 'public', lambda y: with_day_off(date(y, 7, 4))),
    'labor_day': ('Labor Day', 'public', lambda y: [nth_weekday(y, 9, MONDAY, 1)]),
    'thanksgiving': ('Thanksgiving Day', 'public', lambda y: [nth_weekday(y, 11, THURSDAY, 4)]),
    'christmas': ('Christmas Day', 'public', lambda y: with_day_off(date(y, 12, 25))),
    'mlk_day': ('MLK Day', 'federal', lambda y: [nth_weekday(y, 1, MONDAY, 3)]),
    'presidents_day': ("Washington's Birthday", 'federal', lambda y: [nth_weekday(y, 2, MONDAY, 3)]),
    'juneteenth': ('Juneteenth', 'federal', lambda y: with_day_off(date(y, 6, 19))),
    'columbus_day': ('Columbus Day', 'federal', lambda y: [nth_weekday(y, 10, MONDAY, 2)]),
    'veterans_day': ('Veterans Day', 'federal', lambda y: with_day_off(date(y, 11, 11))),
    'good_friday': ('Good Friday', 'other', lambda y: [easter(y) - timedelta(days=2)]),
    'easter': ('Easter', 'other', lambda y: [easter(y)]),
    'easter_monday': ('Easter Monday', 'other', lambda y: [easter(y) + timedelta(days=1)]),
    'pentecost': ('Christian Pentecost', 'other', lambda y: [easter(y) + timedelta(days=49)]),
    'orthodox_good_friday': ('Orthodox Good Friday', 'other', lambda y: [orthodox_easter(y) - timedelta(days=2)]),
    'orthodox_easter': ('Orthodox Easter', 'other', lambda y: [orthodox_easter(y)]),
    'mothers_day': ("Mother's Day", 'other', lambda y: [nth_weekday(y, 5, SUNDAY, 2)]),
    'fathers_day': ("Father's Day", 'other', lambda y: [nth_weekday(y, 6, SUNDAY, 3)]),
    'black_friday': ('Day after Thanksgiving', 'other', lambda y: [nth_weekday(y, 11, THURSDAY, 4) + timedelta(days=1)]),
    'christmas_eve': ('Christmas Eve', 'other', lambda y: [date(y, 12, 24)]),
    'new_years_eve': ("New Year's Eve", 'other', lambda y: [date(y, 12, 31)]),
    'armenian_christmas': ('Armenian Christmas', 'other', lambda y: [date(y, 1, 6)]),
    'orthodox_christmas': ('Orthodox & Coptic Christmas', 'other', lambda y: [date(y, 1, 7)]),
    'rosh_hashana': ('Rosh HaShana', 'other', lambda y: [rosh_hashana(y), rosh_hashana(y) + timedelta(days=1)]),
    'yom_kippur': ('Yom Kippur', 'other', lambda y: [rosh_hashana(y) + timedelta(days=9)]),
    'sukkot': ('Sukkot', 'other', sukkot_yom_tov),
    'sukkot_chol_hamoed': ('Sukkot (Chol HaMoed)', 'other', sukkot_chol_hamoed),
    'purim': ('Purim', 'other', lambda y: [purim(y)]),
    'passover': ('Passover', 'other', passover_yom_tov),
    'passover_chol_hamoed': ('Passover (Chol HaMoed)', 'other', passover_chol_hamoed),
    'shavuot': ('Shavuot', 'other', shavuot),
}

# Days off that go with another one: Chol HaMoed can only be taken off along with its festival.
PART_OF = {'passover_chol_hamoed': 'passover', 'sukkot_chol_hamoed': 'sukkot'}


def holiday_dates(key, year):
    return HOLIDAYS[key][2](year)


def days_off(keys, start, end):
    """{date: holiday name} for the chosen holidays between start and end, inclusive."""
    found = {}
    for year in range(start.year - 1, end.year + 2):  # observed days can cross into the next or last year
        for key in keys:
            name = HOLIDAYS[key][0]
            for day in holiday_dates(key, year):
                if start <= day <= end:
                    found.setdefault(day, name)
    return found
