"""Tests for the sealing hash."""

from datetime import date

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.hashing import check_json_value, normalize_newlines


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


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        3,
        0.25,
        "text",
        [],
        {},
        {
            "model": "gpt-4o",
            "temperature": 0.2,
            "stop": ["a", "b"],
            "extra": {"n": None},
        },
    ],
)
def test_check_json_value_accepts_json_compatible_values(value: object) -> None:
    """Scalars, lists and string-keyed mappings pass."""
    check_json_value(value)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (date(2025, 11, 30), "config: date is not JSON compatible"),
        ({1, 2}, "config: set is not JSON compatible"),
        (b"raw", "config: bytes is not JSON compatible"),
        ((1, 2), "config: tuple is not JSON compatible"),
        (float("nan"), "config: NaN and infinity are not valid JSON"),
        (float("inf"), "config: NaN and infinity are not valid JSON"),
        ({1: "a"}, "config: key 1 is not a string"),
        (
            {"stop": ["a", date(2025, 1, 1)]},
            "config.stop[1]: date is not JSON compatible",
        ),
        ({"a": {"b": {2: "x"}}}, "config.a.b: key 2 is not a string"),
    ],
)
def test_check_json_value_rejects_other_values_and_names_the_path(
    value: object, message: str
) -> None:
    """Unsupported values raise E_CONFIG_VALUE, with the location in the message."""
    with pytest.raises(PromptverseError) as caught:
        check_json_value(value)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.CONFIG_VALUE,
        message,
    )
