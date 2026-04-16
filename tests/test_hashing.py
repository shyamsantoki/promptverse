"""Tests for the sealing hash."""

import pytest

from promptverse.hashing import normalize_newlines


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a\r\nb", "a\nb"),
        ("a\rb", "a\nb"),
        ("a\nb", "a\nb"),
        ("a\r\n\r\nb\r", "a\n\nb\n"),
        ("", ""),
    ],
)
def test_normalize_newlines_leaves_only_line_feeds(text: str, expected: str) -> None:
    """Every newline style becomes LF and nothing else changes."""
    assert normalize_newlines(text) == expected
