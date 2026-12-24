"""
Shared Skyfield ephemeris and timescale, loaded lazily on first use.

Each search asks for the span of dates it needs with require(), which picks the
smallest JPL ephemeris covering it: one already downloaded if possible, otherwise
the smallest download. Ephemerides are kept in ~/.supermoon, or in the directory
named by the SUPERMOON_DATA environment variable. A warning is logged (to stderr,
unless logging is configured otherwise) before anything is downloaded.
"""

import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

from skyfield.api import Loader

log = logging.getLogger("supermoon")

DATA_DIR = os.environ.get("SUPERMOON_DATA", str(Path.home() / ".supermoon"))

# searches near a date look a few days either side of the span they are given
SEARCH_MARGIN = timedelta(days=2)
# room needed around a calendar year to evaluate every full moon in it
YEAR_MARGIN = timedelta(days=90)


@dataclass(frozen=True)
class Ephemeris:
    filename: str
    start: datetime
    end: datetime
    megabytes: int

    def covers(self, start, end):
        return self.start <= start and end <= self.end


def _utc(*args):
    return datetime(*args, tzinfo=UTC)


# smallest download first; coverage of the Earth-Moon segment, per JPL
EPHEMERIDES = (
    Ephemeris("de421.bsp", _utc(1899, 7, 29), _utc(2053, 10, 9), 17),
    Ephemeris("de440s.bsp", _utc(1849, 12, 26), _utc(2150, 1, 22), 33),
    Ephemeris("de440.bsp", _utc(1549, 12, 31), _utc(2650, 1, 25), 120),
)


class EphemerisRangeError(ValueError):
    """no available ephemeris covers the dates requested"""


def year_range():
    """first and last calendar years that can be fully evaluated"""
    start = min(e.start for e in EPHEMERIDES) + YEAR_MARGIN
    end = max(e.end for e in EPHEMERIDES) - YEAR_MARGIN
    first = start.year if (start.month, start.day) == (1, 1) else start.year + 1
    last = end.year if (end.month, end.day) == (12, 31) else end.year - 1
    return first, last


MIN_YEAR, MAX_YEAR = year_range()


def earliest():
    """the earliest date a search can start from"""
    return min(e.start for e in EPHEMERIDES) + SEARCH_MARGIN


_active = None  # the Ephemeris searches currently use


def _downloaded(eph):
    return (Path(DATA_DIR) / eph.filename).exists()


def choose(start, end, downloaded=_downloaded):
    """
    the ephemeris to use for dates between start and end
    :param downloaded: predicate telling whether an Ephemeris is already on disk
    :return: Ephemeris, preferring the smallest already downloaded, then the
             smallest download
    """
    candidates = [e for e in EPHEMERIDES if e.covers(start, end)]
    if not candidates:
        first, last = year_range()
        raise EphemerisRangeError(
            f"no JPL ephemeris available here covers {start:%Y-%m-%d} through "
            f"{end:%Y-%m-%d}; supported years are {first} through {last}"
        )
    on_disk = [e for e in candidates if downloaded(e)]
    return (on_disk or candidates)[0]


def require(start, end=None):
    """
    make sure the ephemeris in use covers start through end, switching to (and
    downloading, if needed) a larger one if it does not
    :param start: timezone aware datetime
    :param end: timezone aware datetime, defaults to start
    :raises EphemerisRangeError: when no available ephemeris covers the span
    """
    global _active
    end = end or start
    start, end = start - SEARCH_MARGIN, end + SEARCH_MARGIN
    if _active is not None and _active.covers(start, end):
        return
    eph = choose(start, end)
    _load(eph)
    _active = eph


@cache
def _load(eph):
    if not _downloaded(eph):
        log.warning(
            "Downloading the JPL ephemeris %s (about %d MB) to %s, covering "
            "%d through %d. This happens only once.",
            eph.filename,
            eph.megabytes,
            DATA_DIR,
            eph.start.year,
            eph.end.year,
        )
    return loader()(eph.filename)


@cache
def loader():
    return Loader(DATA_DIR, verbose=False)


def planets():
    """the ephemeris in use, by default the smallest one covering the present"""
    if _active is None:
        require(datetime.now(UTC))
    return _load(_active)


@cache
def timescale():
    return loader().timescale()
