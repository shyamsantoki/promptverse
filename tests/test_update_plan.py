"""Tests for planning a new draft version."""

from datetime import UTC, datetime

import pytest

from promptverse.authoring import validate_type
from promptverse.errors import ErrorCode, PromptverseError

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
