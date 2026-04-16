"""Tests for version ID handling."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.ids import (
    FAKE_NOW_ENV,
    FixedClock,
    SystemClock,
    clock_from_env,
    format_id,
    is_valid_id,
    next_id,
    parse_id,
)

ARABIC_INDIC_ID = "٢٠٢٥١١٣٠T١٩٠٢٣٤Z"

NOW = datetime(2025, 11, 30, 19, 2, 34, 500_000, tzinfo=UTC)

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


def test_next_id_for_a_root_is_the_current_second() -> None:
    """With no parent and nothing taken, the ID is simply the time."""
    assert next_id(NOW, None, set()) == "20251130T190234Z"


def test_next_id_keeps_the_time_when_it_is_after_the_parent() -> None:
    """A parent in the past does not change the result."""
    assert next_id(NOW, "20251130T100000Z", set()) == "20251130T190234Z"


@pytest.mark.parametrize(
    ("parent", "expected"),
    [
        ("20251130T190234Z", "20251130T190235Z"),
        ("20251130T190300Z", "20251130T190301Z"),
        ("20271231T000000Z", "20271231T000001Z"),
    ],
)
def test_next_id_moves_one_second_past_a_parent_that_is_not_earlier(
    parent: str, expected: str
) -> None:
    """A parent at or after the clock (skew) still sorts before the child."""
    assert next_id(NOW, parent, set()) == expected


def test_next_id_skips_ids_that_already_exist() -> None:
    """Colliding IDs are bumped a second at a time until one is free."""
    taken = {"20251130T190234Z", "20251130T190235Z"}

    assert next_id(NOW, None, taken) == "20251130T190236Z"


def test_next_id_carries_into_the_next_day() -> None:
    """Adding a second at 23:59:59 rolls the date over."""
    assert next_id(NOW, "20251130T235959Z", set()) == "20251201T000000Z"


def test_next_id_rejects_a_malformed_parent() -> None:
    """A parent that is not an ID is reported as a bad version ID."""
    with pytest.raises(PromptverseError) as caught:
        next_id(NOW, "not-an-id", set())

    assert caught.value.code is ErrorCode.BAD_VERSION_ID


def test_system_clock_reports_an_aware_utc_time() -> None:
    """The real clock returns UTC, never a naive or local time."""
    assert SystemClock().now().utcoffset() == timedelta(0)


def test_fixed_clock_always_returns_its_moment() -> None:
    """A fixed clock does not advance between calls."""
    clock = FixedClock(NOW)

    assert (clock.now(), clock.now()) == (NOW, NOW)


def test_clock_from_env_uses_the_system_clock_by_default() -> None:
    """With no hook set, the real clock is used."""
    assert isinstance(clock_from_env({}), SystemClock)


def test_clock_from_env_treats_an_empty_value_as_unset() -> None:
    """An empty variable, as left behind by some shells, does not fix the time."""
    assert isinstance(clock_from_env({FAKE_NOW_ENV: ""}), SystemClock)


def test_clock_from_env_fixes_the_time_from_the_hook() -> None:
    """The hook value is parsed as an ID and frozen."""
    clock = clock_from_env({FAKE_NOW_ENV: "20251130T190234Z"})

    assert clock.now() == datetime(2025, 11, 30, 19, 2, 34, tzinfo=UTC)


def test_clock_from_env_rejects_a_value_that_is_not_an_id() -> None:
    """A malformed hook value fails loudly instead of being ignored."""
    with pytest.raises(PromptverseError) as caught:
        clock_from_env({FAKE_NOW_ENV: "yesterday"})

    assert caught.value.code is ErrorCode.BAD_VERSION_ID
