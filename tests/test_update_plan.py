"""Tests for planning a new draft version."""

from datetime import UTC, datetime

import pytest
from builders import FIRST, SECOND, make_state, make_version

from promptverse.authoring import select_parent, validate_type
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.model import Version

TYPES = ("fix", "feature", "refactor", "chore")
NOW = datetime(2025, 12, 5, 9, 0, 0, tzinfo=UTC)
NEW_ID = "20251205T090000Z"


def test_validate_type_accepts_a_configured_type() -> None:
    """Any type in the list passes."""
    assert [validate_type(name, TYPES) for name in TYPES] == list(TYPES)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("initial", "is reserved for roots"),
        ("nonsense", "is not configured"),
        ("", "is not configured"),
    ],
)
def test_validate_type_rejects_initial_and_unknown_types(
    name: str, reason: str
) -> None:
    """E_BAD_TYPE lists the types that are allowed."""
    with pytest.raises(PromptverseError) as caught:
        validate_type(name, TYPES)

    assert caught.value.code is ErrorCode.BAD_TYPE
    assert caught.value.message == f"the type '{name}' {reason}"
    assert caught.value.hints == ("types are: fix, feature, refactor, chore",)


def two_versions() -> list[Version]:
    """Build a sealed root and a sealed child."""
    return [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
    ]


def test_select_parent_defaults_to_the_active_version() -> None:
    """No --version means derive from what is live."""
    state = make_state(*two_versions(), active=SECOND)

    assert select_parent(state, None) == SECOND


def test_select_parent_resolves_a_given_target_by_id_prefix_or_tag() -> None:
    """A plain target names the parent."""
    state = make_state(*two_versions(), active=SECOND, tags={"stable": FIRST})

    assert [select_parent(state, token) for token in (FIRST, "20251130", "stable")] == [
        FIRST
    ] * 3


def test_select_parent_needs_a_version_when_nothing_is_active() -> None:
    """E_NO_ACTIVE with the flag to pass."""
    with pytest.raises(PromptverseError) as caught:
        select_parent(make_state(*two_versions()), None)

    assert caught.value.code is ErrorCode.NO_ACTIVE
    assert caught.value.hints == ("pass --version PARENT",)


def test_select_parent_reports_a_pointer_to_a_missing_version() -> None:
    """VERSION naming nothing is not guessed around."""
    with pytest.raises(PromptverseError) as caught:
        select_parent(make_state(*two_versions(), active="20251209T000000Z"), None)

    assert caught.value.code is ErrorCode.ACTIVE_MISSING
