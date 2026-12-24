import argparse
import logging
import re
import sys
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from tzlocal import get_localzone

from .core import (
    MAX_YEAR,
    MIN_YEAR,
    describe,
    localize,
    next_supermoons,
    supermoons,
    supermoons_on_date,
    write_csv,
)

helpmsg = """
Supermoon definitions used:
* Richard Nolle (coined the term in 1979): A full or new Moon occurring at a
  distance 90% or greater than the closest perigee for the calendar year.
  https://www.astropro.com/features/tables/cen21ce/suprmoon.html
* Fred Espenak (retired NASA astrophysicist, best known for lunar and solar
  eclipse predictions)- A full Moon occurring at a distance 90% or greater
  of perigee during the current lunation.
  http://astropixels.com/ephemeris/moon/fullperigee2001.html
* Sky and Telescope magazine - A full Moon occurring within 223,000 miles
  (358,884 km)
* TimeandDate.com (Norwegian company offering website and data services on
  time and astronomy)- A full Moon within 360,000 kilometres (223,694 mi)
  https://www.timeanddate.com/astronomy/moon/super-full-moon.html
* Within 1 day of perigee - A full Moon within 24 hours of perigee
"""


OUT_OF_RANGE = (
    f"within the range of the JPL ephemerides (years {MIN_YEAR} through {MAX_YEAR})"
)


class _NoticeHandler(logging.Handler):
    """prints the package's warnings, such as ephemeris downloads, to stderr"""

    def emit(self, record):
        print(f"supermoon: {self.format(record)}", file=sys.stderr, flush=True)


def _show_notices():
    """make sure download notices are shown, whatever logging is configured"""
    log = logging.getLogger("supermoon")
    if not any(isinstance(h, _NoticeHandler) for h in log.handlers):
        log.addHandler(_NoticeHandler(logging.WARNING))
    if log.getEffectiveLevel() > logging.WARNING:
        log.setLevel(logging.WARNING)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="supermoon", formatter_class=argparse.RawTextHelpFormatter, epilog=helpmsg
    )
    parser.add_argument(
        "year",
        type=int,
        nargs="?",
        default=None,
        help="find supermoons for this year (optional, defaults to now onward)",
    )
    parser.add_argument(
        "endyear",
        type=int,
        nargs="?",
        default=None,
        help="last year to find supermoons for (optional)",
    )
    parser.add_argument(
        "--cnt", type=int, default=1, help="moons to show (only without a year)"
    )
    parser.add_argument(
        "--date",
        metavar="YYYY-MM-DD",
        help="show the last supermoon on this month and day before the year,\n"
        "and the next one in the year or later (e.g. 2026-12-25 for Christmas)",
    )
    parser.add_argument(
        "--tz",
        metavar="ZONE",
        help="IANA time zone for dates and times, e.g. America/New_York\n"
        "(defaults to the local time zone)",
    )
    parser.add_argument("-B", "--brief", action="store_true", help="brief output")
    parser.add_argument(
        "-P", "--perigee", action="store_true", help="include perigee time"
    )
    parser.add_argument(
        "-D", "--distance", action="store_true", help="include distances"
    )
    parser.add_argument(
        "-A", "--angulardiameter", action="store_true", help="include angular diameter"
    )
    parser.add_argument(
        "-C", "--csv", action="store_true", help="also write results to supermoons.csv"
    )
    args = parser.parse_args(argv)
    _show_notices()
    if args.tz is None:
        tz = get_localzone()
    else:
        try:
            tz = ZoneInfo(args.tz)
        except (ZoneInfoNotFoundError, ValueError):
            parser.error(f"unknown time zone: {args.tz}")
    options = {
        "perigee": args.perigee,
        "distance": args.distance,
        "angulardiameter": args.angulardiameter,
    }

    if args.date is not None:
        if args.year is not None:
            parser.error("--date cannot be combined with a year")
        if args.cnt != 1:
            parser.error("--cnt cannot be combined with --date")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
            parser.error(f"expecting a date in the format YYYY-MM-DD, got {args.date}")
        try:
            day = date.fromisoformat(args.date)
        except ValueError as err:
            parser.error(f"{args.date} is not a valid date: {err}")
        if not MIN_YEAR <= day.year <= MAX_YEAR:
            parser.error(
                f"Please provide a date in the years {MIN_YEAR} through {MAX_YEAR}, "
                f"got {args.date} (per the JPL ephemerides)"
            )
        previous, upcoming = supermoons_on_date(day, tz)
        on = f"{day:%B} {day.day}"
        if previous is None:
            print(f"No supermoon on {on} before {day.year} {OUT_OF_RANGE}")
        else:
            print(f"The last supermoon on {on} before {day.year} was:")
            print("\n".join(describe(previous, **options)))
        if upcoming is None:
            print(f"No supermoon on {on} in {day.year} or later {OUT_OF_RANGE}")
        else:
            print(f"The next supermoon on {on} in {day.year} or later is:")
            print("\n".join(describe(upcoming, **options)))
        if args.csv:
            _write_csv([r for r in (previous, upcoming) if r is not None])
        return 0

    if args.year is None:
        if args.cnt < 1:
            parser.error(f"expecting count of 1 or more, got {args.cnt}")
        if args.cnt > 1:
            print(f"The next {args.cnt} supermoons will be:")
        else:
            print("The next supermoon will be:")
        results = [localize(r, tz) for r in next_supermoons(count=args.cnt)]
        for result in results:
            print("\n".join(describe(result, **options)))
        if len(results) < args.cnt:
            print(f"Only {len(results)} found {OUT_OF_RANGE}")
        if args.csv:
            _write_csv(results)
        return 0

    if args.cnt != 1:
        parser.error("--cnt cannot be combined with a year")
    if args.endyear is None:
        args.endyear = args.year
    if args.endyear < args.year:
        parser.error(f"endyear ({args.endyear}) is before year ({args.year})")
    for year in (args.year, args.endyear):
        if not MIN_YEAR <= year <= MAX_YEAR:
            parser.error(
                f"Please provide a year between {MIN_YEAR} and {MAX_YEAR}, "
                f"got {year} (per the JPL ephemerides)"
            )
    all_results = []
    for year in range(args.year, args.endyear + 1):
        results = [localize(r, tz) for r in supermoons(year)]
        all_results.extend(results)
        print(f"{len(results)} supermoons during {year}:")
        if not args.brief:
            for result in results:
                print("\n".join(describe(result, **options)))
    if args.csv:
        _write_csv(all_results)
    return 0


def _write_csv(results, filename="supermoons.csv"):
    write_csv(results, filename)
    print(f"Wrote {len(results)} rows to {filename}")


if __name__ == "__main__":
    sys.exit(main())
