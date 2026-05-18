"""Tests for the text and JSON the read commands print."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from promptverse.render import format_id_time, format_time

MOMENT = datetime(2025, 11, 30, 19, 2, 34, tzinfo=UTC)


def test_format_time_defaults_to_utc() -> None:
    """Without a zone the time is shown in UTC, to the minute."""
    assert format_time(MOMENT) == "2025-11-30 19:02 UTC"


def test_format_time_converts_other_zones_to_utc() -> None:
    """A moment given in another zone is converted before it is shown."""
    moment = datetime(
        2025, 12, 1, 0, 32, tzinfo=timezone(timedelta(hours=5, minutes=30))
    )

    assert format_time(moment) == "2025-11-30 19:02 UTC"


@pytest.mark.parametrize(
    ("hours", "minutes", "expected"),
    [
        (1, 0, "2025-11-30 20:02 +01:00"),
        (5, 30, "2025-12-01 00:32 +05:30"),
        (-5, 0, "2025-11-30 14:02 -05:00"),
        (0, 0, "2025-11-30 19:02 +00:00"),
    ],
)
def test_format_time_with_a_zone_shows_local_time_and_the_offset(
    hours: int, minutes: int, expected: str
) -> None:
    """The date can change with the zone, and the offset is written with a colon."""
    zone = timezone(timedelta(hours=hours, minutes=minutes))

    assert format_time(MOMENT, zone) == expected


def test_format_id_time_reads_the_time_from_the_id() -> None:
    """A version ID is a UTC timestamp, so its creation time needs no file."""
    assert format_id_time("20251130T190234Z") == "2025-11-30 19:02 UTC"
    assert format_id_time("20251130T190234Z", timezone(timedelta(hours=1))) == (
        "2025-11-30 20:02 +01:00"
    )
