"""Tests for version field checks."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.model import missing_fields, require_fields

SOURCE = "20251130T190234Z.md"

COMPLETE = {"type": "fix", "message": "added example", "parent": "ROOT"}


def test_missing_fields_is_empty_when_all_are_present() -> None:
    """A complete header has nothing missing."""
    assert missing_fields(COMPLETE) == []


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({}, ["type", "message", "parent"]),
        ({"type": "fix"}, ["message", "parent"]),
        ({"parent": "ROOT", "type": "fix"}, ["message"]),
        ({"type": None, "message": "m", "parent": "ROOT"}, ["type"]),
        ({"type": "", "message": "m", "parent": "ROOT"}, []),
    ],
)
def test_missing_fields_lists_absent_and_null_fields_in_a_fixed_order(
    meta: dict[str, object], expected: list[str]
) -> None:
    """Absent and null fields are missing. An empty string is a bad value instead."""
    assert missing_fields(meta) == expected


def test_require_fields_accepts_a_complete_header() -> None:
    """Nothing is raised when every field is present."""
    require_fields(COMPLETE, SOURCE)


@pytest.mark.parametrize(
    ("meta", "message"),
    [
        ({}, "missing required fields: type, message, parent"),
        ({"type": "fix", "parent": "ROOT"}, "missing required field: message"),
        ({"message": "m"}, "missing required fields: type, parent"),
    ],
)
def test_require_fields_names_every_missing_field(
    meta: dict[str, object], message: str
) -> None:
    """The error lists all missing fields at once, with singular or plural wording."""
    with pytest.raises(PromptverseError) as caught:
        require_fields(meta, SOURCE)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.FIELD,
        f"{SOURCE}: {message}",
    )


def test_require_fields_includes_a_hint_about_the_front_matter() -> None:
    """The error tells the author where the fields belong."""
    with pytest.raises(PromptverseError) as caught:
        require_fields({}, SOURCE)

    assert caught.value.hints == (
        "a version file needs type, message and parent in its front matter",
    )


def test_an_empty_front_matter_block_reports_all_three_fields() -> None:
    """A version file with an empty block fails with the full list, as promised."""
    document = parse_document("---\n---\n\nbody", SOURCE)

    with pytest.raises(PromptverseError) as caught:
        require_fields(document.meta, SOURCE)

    assert caught.value.render() == (
        "error[E_FIELD]: 20251130T190234Z.md: "
        "missing required fields: type, message, parent\n"
        "  hint: a version file needs type, message and parent in its front matter"
    )
