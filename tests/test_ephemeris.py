"""
choosing, downloading and running out of ephemerides
"""

import logging
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from supermoon import (
    cli,
    ephemeris,
    next_supermoons,
    previous_supermoon,
    supermoons,
    supermoons_on_date,
)
from supermoon import next_supermoon as next_sm
from supermoon.cli import main
from supermoon.ephemeris import (
    EPHEMERIDES,
    MAX_YEAR,
    MIN_YEAR,
    Ephemeris,
    EphemerisRangeError,
    choose,
)

DE421, DE440S, DE440 = EPHEMERIDES


def utc(*args):
    return datetime(*args, tzinfo=UTC)


def nothing_downloaded(eph):
    return False


def test_year_range_is_the_widest_ephemeris_less_margins():
    assert (MIN_YEAR, MAX_YEAR) == (1551, 2648)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (utc(2026, 1, 1), utc(2026, 12, 31), DE421),
        (utc(1899, 6, 1), utc(1900, 1, 1), DE440S),
        (utc(2100, 1, 1), utc(2100, 2, 1), DE440S),
        (utc(1700, 1, 1), utc(1700, 2, 1), DE440),
        (utc(MIN_YEAR, 1, 1), utc(MAX_YEAR, 12, 31), DE440),
    ],
)
def test_choose_smallest_download(start, end, expected):
    assert choose(start, end, downloaded=nothing_downloaded) is expected


def test_choose_prefers_one_already_downloaded():
    assert choose(utc(2026, 1, 1), utc(2026, 2, 1), lambda e: e is DE440) is DE440
    # but not one that does not cover the dates
    assert choose(utc(1700, 1, 1), utc(1700, 2, 1), lambda e: e is DE421) is DE440


@pytest.mark.parametrize(
    ("start", "end"),
    [(utc(1500, 1, 1), utc(1500, 2, 1)), (utc(2026, 1, 1), utc(2700, 1, 1))],
)
def test_choose_out_of_range(start, end):
    with pytest.raises(EphemerisRangeError, match="supported years are 1551 through"):
        choose(start, end)


def test_download_warning(monkeypatch, caplog):
    fake = Ephemeris("fake.bsp", utc(2000, 1, 1), utc(2100, 1, 1), 42)
    monkeypatch.setattr(ephemeris, "loader", lambda: lambda name: f"loaded {name}")
    with caplog.at_level(logging.WARNING, logger="supermoon"):
        assert ephemeris._load(fake) == "loaded fake.bsp"
    assert "Downloading the JPL ephemeris fake.bsp (about 42 MB)" in caplog.text


def test_no_warning_when_already_downloaded(caplog):
    with caplog.at_level(logging.WARNING, logger="supermoon"):
        ephemeris.require(utc(2026, 1, 1))
    assert ephemeris._active is DE421
    assert "Downloading" not in caplog.text


@pytest.mark.parametrize("year", [1900, 2052])
def test_de421_limits(only_de421, year):
    """the margins leave room to evaluate every full moon of an edge year"""
    results = supermoons(year)
    assert 2 <= len(results) <= 8
    assert all(r["fullmoon"]["date"].year == year for r in results)


def test_searches_return_none_past_the_ephemerides(only_de421):
    assert previous_supermoon(utc(1899, 10, 15)) is None
    assert next_sm(utc(2053, 9, 1)) is None
    ny = ZoneInfo("America/New_York")
    last, upcoming = supermoons_on_date(date(2026, 10, 31), ny)
    assert last["fullmoon"]["localdate"].date() == date(1955, 10, 31)
    assert upcoming is None  # 2077, beyond DE421


def test_cli_reports_running_out(only_de421, capsys):
    assert main(["--date", "2026-10-31", "--tz", "America/New_York"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "The last supermoon on October 31 before 2026 was:"
    assert out[2].startswith("No supermoon on October 31 in 2026 or later within")


def test_february_29(only_de421):
    last, upcoming = supermoons_on_date(date(2028, 2, 29), ZoneInfo("UTC"))
    for result in (last, upcoming):
        assert result is None or result["fullmoon"]["localdate"].day == 29


@pytest.mark.parametrize(
    "argv",
    [
        ["--date", f"{MIN_YEAR - 1}-12-31"],
        ["--date", f"{MAX_YEAR + 1}-01-01"],
        [str(MIN_YEAR - 1)],
        [str(MAX_YEAR + 1)],
    ],
)
def test_cli_rejects_years_beyond_every_ephemeris(argv):
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2


def test_previous_supermoon_near_the_end(only_de421):
    """full moons too close to the end to evaluate are skipped, not fatal"""
    found = previous_supermoon(utc(2053, 9, 1))
    assert found["fullmoon"]["date"].date() == date(2052, 12, 6)


def test_next_supermoon_near_the_start(only_de421):
    """full moons too close to the start to evaluate are skipped, not fatal"""
    found = next_sm(utc(1899, 8, 15))
    assert found["fullmoon"]["date"].date() == date(1900, 8, 10)


@pytest.mark.parametrize(
    "search",
    [
        lambda: next_sm(utc(1400, 1, 1)),
        lambda: next_supermoons(3, dt=utc(1400, 1, 1)),
        lambda: previous_supermoon(utc(2700, 1, 1)),
    ],
)
def test_start_outside_every_ephemeris_raises(search):
    with pytest.raises(EphemerisRangeError):
        search()


@pytest.fixture
def notice_logger():
    log = logging.getLogger("supermoon")
    handlers, level = list(log.handlers), log.level
    yield log
    log.handlers[:] = handlers
    log.setLevel(level)


def test_cli_shows_download_notices(notice_logger, capsys):
    notice_logger.setLevel(logging.ERROR)  # as a host application might
    assert main(["2025", "-B"]) == 0
    notice_logger.warning("Downloading something")
    assert "supermoon: Downloading something" in capsys.readouterr().err
    main(["2025", "-B"])  # only one handler, however often main runs
    assert sum(isinstance(h, cli._NoticeHandler) for h in notice_logger.handlers) == 1
