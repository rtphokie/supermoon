"""
describe(), CSV output and the command line interface
"""

import csv
import subprocess
import sys
from datetime import UTC, datetime

import pytest

from supermoon import describe, next_supermoon, supermoons, write_csv
from supermoon.cli import main
from supermoon.core import CSV_FIELDS, KM_TO_MI


def utc(*args):
    return datetime(*args, tzinfo=UTC)


@pytest.fixture
def nov2016():
    return next_supermoon(dt=utc(2016, 11, 1))


def with_definitions(result, *names):
    result = dict(result)
    result["definitions"] = {k: k in names for k in result["definitions"]}
    return result


def test_describe_all_definitions(nov2016):
    lines = describe(nov2016)
    assert len(lines) == 1
    assert lines[0].endswith("according to all known definitions")
    assert "(13:52 UTC)" in lines[0]


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["Nolle"], "according to Nolle"),
        (["Espenak", "Nolle"], "according to Espenak and Nolle"),
        (
            ["Time & Date", "Espenak", "Nolle"],
            "according to Time & Date, Espenak, and Nolle",
        ),
    ],
)
def test_describe_lists_definitions(nov2016, names, expected):
    line = describe(with_definitions(nov2016, *names))[0]
    assert line.endswith(expected)


def test_describe_no_definitions(nov2016):
    line = describe(with_definitions(nov2016))[0]
    assert line.endswith(", not a supermoon by any known definition")


def test_describe_options(nov2016):
    lines = describe(nov2016, perigee=True, distance=True, angulardiameter=True)
    assert len(lines) == 3
    assert "356,520.2 km (221,531.3 mi)" in lines[0]
    assert lines[1].startswith("   angular diameter:")
    assert "perigee:" in lines[2]
    assert "(2.51 hours from full moon)" in lines[2]
    assert "356,509.0 km" in lines[2]


def test_write_csv(tmp_path):
    results = supermoons(2025)
    path = tmp_path / "out.csv"
    write_csv(results, str(path))
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(results)
    assert tuple(rows[0].keys()) == CSV_FIELDS
    for row, r in zip(rows, results, strict=True):
        assert int(row["perigee_distance_km"]) == int(r["perigee"]["distance"])
        assert int(row["perigee_distance_mi"]) == round(
            r["perigee"]["distance"] * KM_TO_MI
        )
        assert row["fullmoon_local_date"].startswith(
            r["fullmoon"]["localdate"].strftime("%Y-%m-%d %H:%M")
        )
        assert float(row["angular_diameter"]) == pytest.approx(
            r["angular diameter raw"]
        )


def test_cli_year(capsys):
    assert main(["2025"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"{len(supermoons(2025))} supermoons during 2025:"
    assert len(out) == 1 + len(supermoons(2025))


def test_cli_year_range_brief(capsys):
    assert main(["2024", "2025", "-B"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"{len(supermoons(2024))} supermoons during 2024:",
        f"{len(supermoons(2025))} supermoons during 2025:",
    ]


def test_cli_csv(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["2025", "-B", "--csv"]) == 0
    assert (
        f"Wrote {len(supermoons(2025))} rows to supermoons.csv"
        in capsys.readouterr().out
    )
    assert (tmp_path / "supermoons.csv").exists()


def test_cli_next(capsys):
    assert main(["--cnt", "2"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "The next 2 supermoons will be:"
    assert len(out) == 3


@pytest.mark.parametrize(
    "argv",
    [
        ["1550"],
        ["2025", "2649"],
        ["2025", "2024"],
        ["2025", "--cnt", "3"],
        ["--cnt", "0"],
        ["notayear"],
        ["--date", "2026-13-01"],
        ["--date", "12/24/2026"],
        ["--date", "1550-12-31"],
        ["--date", "2026-12-24", "2026"],
        ["--date", "2026-12-24", "--cnt", "2"],
        ["--date", "2026-12-24", "--tz", "Not/AZone"],
    ],
)
def test_cli_rejects_bad_input(argv):
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (
            ["--date", "2026-12-25", "--tz", "America/New_York"],
            [
                "The last supermoon on December 25 before 2026 was:",
                "Sat 12/25/1920 07:37 AM EST",
                "The next supermoon on December 25 in 2026 or later is:",
                "Mon 12/25/2034 03:54 AM EST",
            ],
        ),
        (
            # the December 2026 full moon is on the 24th by UTC (but the 23rd in EST)
            ["--date", "2026-12-24", "--tz", "UTC"],
            [
                "The last supermoon on December 24 before 2026 was:",
                "Mon 12/24/2007 01:15 AM UTC",
                "The next supermoon on December 24 in 2026 or later is:",
                "Thu 12/24/2026 01:28 AM UTC",
            ],
        ),
    ],
)
def test_cli_date(capsys, argv, expected):
    assert main(argv) == 0
    out = [line.lstrip() for line in capsys.readouterr().out.splitlines()]
    assert len(out) == len(expected)
    for line, start in zip(out, expected, strict=True):
        assert line.startswith(start)


def test_cli_tz_applies_to_year(capsys):
    assert main(["2016", "--tz", "Asia/Tokyo"]) == 0
    out = capsys.readouterr().out
    assert "Mon 11/14/2016 10:52 PM JST (13:52 UTC)" in out


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("2026-11-31", "2026-11-31 is not a valid date: day is out of range for month"),
        ("2026-02-29", "2026-02-29 is not a valid date: day is out of range for month"),
        ("2026-13-01", "2026-13-01 is not a valid date: month must be in 1..12"),
        ("12/24/2026", "expecting a date in the format YYYY-MM-DD, got 12/24/2026"),
        ("20261224", "expecting a date in the format YYYY-MM-DD, got 20261224"),
    ],
)
def test_cli_date_errors(capsys, value, message):
    with pytest.raises(SystemExit):
        main(["--date", value])
    assert message in capsys.readouterr().err


def test_python_dash_m():
    proc = subprocess.run(
        [sys.executable, "-m", "supermoon", "2025", "-B"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout.startswith(f"{len(supermoons(2025))} supermoons during 2025:")
