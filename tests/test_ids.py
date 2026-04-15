"""Tests for version ID handling."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.ids import format_id, is_valid_id, parse_id

ARABIC_INDIC_ID = "٢٠٢٥١١٣٠T١٩٠٢٣٤Z"

VALID_IDS = ["20251130T190234Z", "20240229T000000Z", "20251231T235959Z"]

INVALID_IDS = [
    "",
    "20251139T190234Z",
    "20251130T250000Z",
    "20230229T000000Z",
    "20251130T190234",
    "20251130T190234z",
    "2025113T190234Z",
    "20251130T1902345Z",
    "20251130 190234Z",
    ARABIC_INDIC_ID,
]


def test_parse_id_returns_the_utc_time_it_encodes() -> None:
    """A valid ID parses to a timezone-aware UTC datetime."""
    assert parse_id("20251130T190234Z") == datetime(2025, 11, 30, 19, 2, 34, tzinfo=UTC)


@pytest.mark.parametrize("text", INVALID_IDS)
def test_parse_id_rejects_malformed_or_impossible_ids(text: str) -> None:
    """Wrong widths, impossible dates and non-ASCII digits are all rejected."""
    with pytest.raises(PromptverseError) as caught:
        parse_id(text)

    assert caught.value.code is ErrorCode.BAD_VERSION_ID


@pytest.mark.parametrize("text", VALID_IDS)
def test_is_valid_id_accepts_real_timestamps(text: str) -> None:
    """Real dates, including a leap day, are valid."""
    assert is_valid_id(text)


@pytest.mark.parametrize("text", INVALID_IDS)
def test_is_valid_id_rejects_bad_input(text: str) -> None:
    """Anything ``parse_id`` rejects is not valid."""
    assert not is_valid_id(text)


def test_format_id_writes_utc_to_the_second() -> None:
    """A UTC datetime formats to the fixed-width ID."""
    moment = datetime(2025, 11, 30, 19, 2, 34, tzinfo=UTC)

    assert format_id(moment) == "20251130T190234Z"


def test_format_id_drops_sub_second_precision() -> None:
    """Microseconds are truncated, not rounded."""
    moment = datetime(2025, 11, 30, 19, 2, 34, 999_999, tzinfo=UTC)

    assert format_id(moment) == "20251130T190234Z"


def test_format_id_converts_other_zones_to_utc() -> None:
    """A moment in UTC+01:30 is converted before formatting."""
    moment = datetime(
        2025, 11, 30, 20, 32, 34, tzinfo=timezone(timedelta(hours=1, minutes=30))
    )

    assert format_id(moment) == "20251130T190234Z"


def test_format_id_refuses_a_naive_datetime() -> None:
    """A datetime without a zone is a bug in the caller."""
    with pytest.raises(ValueError, match="timezone-aware"):
        format_id(datetime(2025, 11, 30, 19, 2, 34))


def test_format_id_round_trips_through_parse_id() -> None:
    """Parsing a formatted ID gives back the same moment."""
    moment = datetime(2025, 11, 30, 19, 2, 34, tzinfo=UTC)

    assert parse_id(format_id(moment)) == moment
