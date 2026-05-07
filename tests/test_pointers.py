"""Tests for the VERSION and TAGS file formats."""

import pytest

from promptverse.pointers import parse_active, render_active


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("20251130T190234Z\n", "20251130T190234Z"),
        ("20251130T190234Z", "20251130T190234Z"),
        ("  20251130T190234Z \r\n", "20251130T190234Z"),
        ("", None),
        ("\n", None),
        ("  \n\t\n", None),
    ],
)
def test_parse_active_returns_the_id_or_none(text: str, expected: str | None) -> None:
    """Whitespace around the ID is ignored, and blank text means no active version."""
    assert parse_active(text) == expected


def test_parse_active_does_not_judge_the_id() -> None:
    """Junk is returned as it is, so validate can report it later."""
    assert parse_active("not-an-id\n") == "not-an-id"


@pytest.mark.parametrize(
    ("version_id", "expected"),
    [("20251130T190234Z", "20251130T190234Z\n"), (None, ""), ("", "")],
)
def test_render_active_writes_the_id_and_a_newline_or_nothing(
    version_id: str | None, expected: str
) -> None:
    """An active version gets one line, none gets an empty file."""
    assert render_active(version_id) == expected
