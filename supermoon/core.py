"""
In general, a supermoon is a full moon which occurs near the closest point in its
orbit making it appear bigger and brighter. However, there is no official nor even
consistent definition for the concept of supermoon leading to disagreements on which
full moons should receive the label and which should not.

Known definitions are calculated here
  * Richard Nolle
      rule 1 (1979) - A full or new Moon occurring at a distance 90% or greater than
                      the perigee in a given orbit
                      Dell Horoscope, 1979
      rule 2 (2000) - A full or new Moon occurring at a distance 90% or greater than
                      mean perigee
                      https://www.astropro.com/features/articles/supermoon/
      rule 3 (2011) - A full or new Moon occurring at a distance 90% or greater than
                      the closest perigee for the calendar year. This definition is
                      also preferred by EarthSky.com
                      https://earthsky.org/astronomy-essentials/why-experts-disagree-on-what-makes-a-supermoon#nolle
                      https://www.astropro.com/features/tables/cen21ce/suprmoon.html
  * Fred Espenak - A full or new Moon occurring at a distance 90% or greater of
    perigee during the current lunation, also used by EarthSky
    http://astropixels.com/ephemeris/moon/fullperigee2001.html
  * Sky and Telescope magazine - A full Moon within 223,000 miles (358,884 km) of Earth
  * TimeandDate.com - A full Moon within 360,000 kilometres (223,694 mi) of Earth
    https://www.timeanddate.com/astronomy/moon/super-full-moon.html
    https://www.timeanddate.com/moon/phases/
"""

import csv
from datetime import UTC, datetime, timedelta
from functools import cache, lru_cache
from pathlib import Path

from tzlocal import get_localzone

from ._util import as_utc
from .apsis import apsides, next_apogee
from .ephemeris import MAX_YEAR, MIN_YEAR, EphemerisRangeError, earliest, require
from .lunarphases import next_full_moon, phases

KM_TO_MI = 0.621371

# supermoon definition thresholds
SKY_AND_TELESCOPE_KM = 358884  # 223,000 miles
TIME_AND_DATE_KM = 360000
RELATIVE_DISTANCE = 0.9  # Espenak and Nolle: 90% of the way from apogee to perigee
PERIGEE_SECONDS = 86400  # within 1 day of perigee

CSV_FIELDS = (
    "fullmoon_local_date",
    "perigee_local_date",
    "perigee_distance_km",
    "perigee_distance_mi",
    "angular_diameter",
)


def next_supermoon(dt=None):
    """
    calculates when the next supermoon will occur based on known criteria
    :param dt: timezone aware datetime, defaults to current time (UTC)
    :return: dictionary, or None if there is none before the ephemerides end
    :raises EphemerisRangeError: if dt itself is outside every ephemeris
    """
    t = as_utc(dt)
    require(t)
    try:
        while True:
            fm_date, result = _candidate(t)
            if result is not None and _is_supermoon(result):
                return result
            t = fm_date + timedelta(days=1)
    except EphemerisRangeError:
        return None


def _candidate(t):
    """
    the first full moon after t: its date, and its evaluation by _full_moon, or
    None when it is too close to the ends of the ephemerides to evaluate
    :raises EphemerisRangeError: if the full moon itself cannot be found
    """
    fm_date, _, _ = next_full_moon(t)
    try:
        return fm_date, _full_moon(t)
    except EphemerisRangeError:
        return fm_date, None


@lru_cache(maxsize=512)
def _full_moon(dt):
    """
    evaluates the first full moon after dt against each supermoon definition
    """
    # find datetime and distance of next full moon from the date given
    fm_date, fm_dist, diameter = next_full_moon(dt)

    # perigee nearest the full moon and the apogee after it (for Espenak definition)
    window = timedelta(days=16)
    perigees = apsides(fm_date - window, fm_date + window, "min")
    p_date, p_dist = min(perigees, key=lambda p: abs(p[0] - fm_date))
    p_dist = round(p_dist, 0)
    _, a_dist = next_apogee(p_date)

    rel_dist_orbit = (a_dist - fm_dist) / (a_dist - p_dist)

    # find closest perigee and furthest apogee of the year for (Nolle definition)
    min_perigee, max_apogee = _year_extremes(fm_date.year)
    rel_dist_year = (max_apogee - fm_dist) / (max_apogee - min_perigee)

    # time separation between perigee and full moon (for within 24 hours definition)
    perigeedelta = abs((p_date - fm_date).total_seconds())

    return {
        "definitions": {
            "Sky & Telescope": bool(fm_dist <= SKY_AND_TELESCOPE_KM),
            "Time & Date": bool(fm_dist <= TIME_AND_DATE_KM),
            "Espenak": bool(rel_dist_orbit >= RELATIVE_DISTANCE),
            "Nolle": bool(rel_dist_year >= RELATIVE_DISTANCE),
            "within 1 day of perigee": perigeedelta <= PERIGEE_SECONDS,
        },
        "relative distance": {
            "thisorbit": float(rel_dist_orbit),
            "thisyear": float(rel_dist_year),
        },
        "fullmoon": {
            "date": fm_date,
            "localdate": fm_date.astimezone(get_localzone()),
            "distance": float(fm_dist),
        },
        "perigee": {
            "date": p_date,
            "localdate": p_date.astimezone(get_localzone()),
            "distance": float(p_dist),
        },
        "full perigee delta seconds": perigeedelta,
        "full perigee delta hours": perigeedelta / 3600,
        "angular diameter": str(diameter),
        "angular diameter raw": diameter.degrees,
    }


@cache
def _year_extremes(year):
    """
    distance of the closest perigee and furthest apogee during a calendar year (UTC)
    """
    start = datetime(year=year, month=1, day=1, tzinfo=UTC)
    end = datetime(year=year + 1, month=1, day=1, tzinfo=UTC)
    min_perigee = min(d for _, d in apsides(start, end, "min"))
    max_apogee = max(d for _, d in apsides(start, end, "max"))
    return round(min_perigee, 0), round(max_apogee, 0)


def _is_supermoon(result):
    return any(result["definitions"].values())


def previous_supermoon(dt=None):
    """
    the most recent supermoon before dt
    :param dt: timezone aware datetime, defaults to current time (UTC)
    :return: dictionary, as returned by next_supermoon, or None if there is none
             after the ephemerides begin
    :raises EphemerisRangeError: if dt itself is outside every ephemeris
    """
    # searches started from different dates find the same full moon a few
    # microseconds apart, so one at dt itself must not count as before it
    end = as_utc(dt) - timedelta(seconds=1)
    require(end)
    window = timedelta(days=90)
    first = earliest()
    while end > first:
        start = max(end - window, first)
        found = None
        t = start
        try:
            while True:
                fm_date, result = _candidate(t)
                if fm_date >= end:
                    break
                if result is not None and _is_supermoon(result):
                    found = result
                t = fm_date + timedelta(days=1)
        except EphemerisRangeError:
            pass  # near the end of the ephemerides; keep what was found
        if found is not None:
            return found
        end = start
    return None


def supermoons_on_date(day, tz=None):
    """
    the most recent supermoon before, and the next on or after, day whose full moon
    falls on the same calendar day (month and day) in tz, e.g. on Christmas
    :param day: datetime.date, giving the calendar day and the year to search from
    :param tz: tzinfo, defaults to the local time zone
    :return: tuple of (previous, next) dictionaries, as returned by next_supermoon,
             with their localdate values in tz; either is None if there is none
             within the ephemerides
    """
    tz = tz or get_localzone()
    if not MIN_YEAR <= day.year <= MAX_YEAR:
        raise ValueError(
            f"date must be in the years {MIN_YEAR} through {MAX_YEAR} "
            f"(per the JPL ephemerides), got {day}"
        )

    def search(years):
        try:
            for year in years:
                result = _supermoon_on(year, day.month, day.day, tz)
                if result is not None:
                    return result
        except EphemerisRangeError:
            pass
        return None

    return (
        search(range(day.year - 1, MIN_YEAR - 1, -1)),
        search(range(day.year, MAX_YEAR + 1)),
    )


def _supermoon_on(year, month, day, tz):
    """the supermoon whose full moon falls on this calendar day in tz, if any"""
    try:
        start = datetime(year, month, day, tzinfo=tz)
    except ValueError:  # February 29 in a common year
        return None
    # a calendar day is not always 24 hours long, where clocks change
    end = (start + timedelta(days=1)).astimezone(UTC)
    start = start.astimezone(UTC)
    if not phases(start, days=(end - start) / timedelta(days=1), phases=[2]):
        return None
    result = _full_moon(start)
    return localize(result, tz) if _is_supermoon(result) else None


def localize(result, tz):
    """
    copy of result with its localdate values expressed in tz
    :param result: dictionary, as returned by next_supermoon
    :param tz: tzinfo
    :return: dictionary
    """
    result = dict(result)
    for key in ("fullmoon", "perigee"):
        result[key] = {**result[key], "localdate": result[key]["date"].astimezone(tz)}
    return result


def next_supermoons(count=1, dt=None):
    """
    the next count supermoons on or after dt
    :param count: number of supermoons to return
    :param dt: timezone aware datetime, defaults to current time (UTC)
    :return: list of dictionaries, as returned by next_supermoon; shorter than
             count if the ephemerides end first
    """
    results = []
    for _ in range(count):
        result = next_supermoon(dt=dt)
        if result is None:
            break
        results.append(result)
        dt = result["fullmoon"]["date"] + timedelta(days=1)
    return results


def supermoons(year):
    """
    all supermoons during a calendar year (UTC)
    :param year: year between 1900 and 2050
    :return: list of dictionaries, as returned by next_supermoon
    """
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise ValueError(
            f"year must be between {MIN_YEAR} and {MAX_YEAR} "
            f"(per the JPL ephemerides), got {year}"
        )
    results = []
    dt = datetime(year=year, month=1, day=1, tzinfo=UTC)
    while True:
        result = next_supermoon(dt=dt)
        if result is None or result["fullmoon"]["date"].year != year:
            break
        results.append(result)
        dt = result["fullmoon"]["date"] + timedelta(days=1)
    return results


def describe(result, perigee=False, distance=False, angulardiameter=False):
    """
    human readable description of a supermoon
    :param result: dictionary, as returned by next_supermoon
    :return: list of lines
    """
    lines = []
    fullmoon, perigee_info = result["fullmoon"], result["perigee"]
    msgstr = (
        f"{fullmoon['localdate']:%a %m/%d/%Y %I:%M %p %Z} ({fullmoon['date']:%H:%M %Z})"
    )
    if distance:
        msgstr += f" {_km_mi(fullmoon['distance'])}"
    met = [name for name, meets in result["definitions"].items() if meets]
    if not met:
        lines.append(f"  {msgstr}, not a supermoon by any known definition")
    else:
        if len(met) == len(result["definitions"]):
            definitions = "all known definitions"
        elif len(met) <= 2:
            definitions = " and ".join(met)
        else:
            definitions = f"{', '.join(met[:-1])}, and {met[-1]}"
        lines.append(f"  {msgstr} according to {definitions}")
    if angulardiameter:
        lines.append(f"   angular diameter: {result['angular diameter']}")
    if perigee:
        distmsgstr = (
            f"   perigee: {perigee_info['localdate']:%m/%d/%Y %H:%M %Z}"
            f" ({result['full perigee delta hours']:.2f} hours from full moon)"
        )
        if distance:
            distmsgstr += f" {_km_mi(perigee_info['distance'])}"
        lines.append(distmsgstr)
    return lines


def _km_mi(km):
    return f"{km:,} km ({km * KM_TO_MI:,.1f} mi)"


def csv_row(result):
    """
    flattened summary of a supermoon, suitable for CSV output
    :param result: dictionary, as returned by next_supermoon
    :return: dictionary
    """
    return {
        "fullmoon_local_date": result["fullmoon"]["localdate"].strftime(
            "%Y-%m-%d %H:%M %Z"
        ),
        "perigee_local_date": result["perigee"]["localdate"].strftime(
            "%Y-%m-%d %H:%M %Z"
        ),
        "perigee_distance_km": int(result["perigee"]["distance"]),
        "perigee_distance_mi": round(result["perigee"]["distance"] * KM_TO_MI),
        "angular_diameter": result["angular diameter raw"],
    }


def write_csv(results, filename="supermoons.csv"):
    """
    write supermoons to a CSV file
    :param results: list of dictionaries, as returned by next_supermoon
    :param filename: file to write
    """
    with Path(filename).open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(csv_row(result) for result in results)
