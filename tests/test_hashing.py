"""Tests for the sealing hash."""

from datetime import date

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.hashing import check_json_value, compute_hash, normalize_newlines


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


PLAIN_BODY = "You are an onboarding assistant. Ask the user: ${question}\n"
PLAIN_CONFIG = {"model": "gpt-4o", "temperature": 0.2}
PLAIN_DIGEST = "b4ae8479899f7c4c37e1a3fc910e83a1de6973651bbf993835719038e675730b"
EMPTY_DIGEST = "3087a0d992cacd006cdbd058681859287c6cf37390a75c218cc1576039a8d6f7"
UNICODE_DIGEST = "83f8f0146efe2800ca5338bfc95d51535380cabfcc22389dd30cbfc53b9217f3"


def test_compute_hash_matches_the_value_from_the_spec_formula() -> None:
    """The digest equals one computed separately from the spec's definition."""
    assert compute_hash(PLAIN_BODY, PLAIN_CONFIG) == PLAIN_DIGEST


def test_compute_hash_treats_a_missing_config_as_empty() -> None:
    """None and an empty mapping hash the same."""
    assert compute_hash("", None) == compute_hash("", {}) == EMPTY_DIGEST


def test_compute_hash_does_not_escape_non_ascii_text() -> None:
    """Non-ASCII characters are hashed as UTF-8 text, not as escape sequences."""
    assert compute_hash("caf\u00e9 \u2713\n", {}) == UNICODE_DIGEST


def test_compute_hash_ignores_the_newline_style() -> None:
    """The same text with CRLF newlines gets the same digest."""
    crlf_body = PLAIN_BODY.replace("\n", "\r\n")

    assert compute_hash(crlf_body, PLAIN_CONFIG) == PLAIN_DIGEST


def test_compute_hash_ignores_config_key_order() -> None:
    """Keys are sorted, so the order in the file does not matter."""
    reordered = {"temperature": 0.2, "model": "gpt-4o"}

    assert compute_hash(PLAIN_BODY, reordered) == PLAIN_DIGEST


def test_compute_hash_changes_when_the_body_changes() -> None:
    """A one character edit to the body gives a different digest."""
    assert compute_hash(PLAIN_BODY + " ", PLAIN_CONFIG) != PLAIN_DIGEST


def test_compute_hash_changes_when_the_config_changes() -> None:
    """A different config value gives a different digest."""
    assert (
        compute_hash(PLAIN_BODY, {"model": "gpt-4o", "temperature": 0.4})
        != PLAIN_DIGEST
    )


def test_compute_hash_is_64_lowercase_hex_characters() -> None:
    """The digest has the shape the spec stores in ``sha256``."""
    digest = compute_hash(PLAIN_BODY, PLAIN_CONFIG)

    assert len(digest) == 64
    assert digest == digest.lower()
    assert set(digest) <= set("0123456789abcdef")


def test_compute_hash_rejects_config_that_is_not_json_compatible() -> None:
    """A date in the config raises instead of being hashed by its repr."""
    with pytest.raises(PromptverseError) as caught:
        compute_hash("body", {"when": date(2025, 11, 30)})

    assert caught.value.code is ErrorCode.CONFIG_VALUE
