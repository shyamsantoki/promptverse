"""Tests for placeholder scanning."""

import pytest

from promptverse.placeholders import find_placeholders


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Ask the user: ${question}", ["question"]),
        ("${a} and ${b}", ["a", "b"]),
        ("${b} then ${a} then ${b}", ["b", "a"]),
        ("${_private} ${x1} ${X_Y}", ["_private", "x1", "X_Y"]),
        ("line one ${a}\nline two ${b}\n", ["a", "b"]),
        ("", []),
        ("no variables here", []),
    ],
)
def test_find_placeholders_returns_distinct_names_in_order_of_first_use(
    body: str, expected: list[str]
) -> None:
    """Repeats are dropped and the first appearance decides the order."""
    assert find_placeholders(body) == expected


@pytest.mark.parametrize(
    "body",
    [
        "$name is not a placeholder",
        "${ spaced }",
        "${1digit}",
        "${with-dash}",
        "${}",
        "${unclosed",
        "$ {x}",
        "price: $5",
    ],
)
def test_find_placeholders_ignores_text_that_only_looks_like_one(body: str) -> None:
    """Bare dollar names and malformed braces are literal text."""
    assert find_placeholders(body) == []


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("$${x}", []),
        ("$$${x}", ["x"]),
        ("$$$${x}", []),
        ("$$ ${x}", ["x"]),
        ("cost $$5 for ${item}", ["item"]),
    ],
)
def test_find_placeholders_treats_a_doubled_dollar_as_an_escape(
    body: str, expected: list[str]
) -> None:
    """The pair is consumed first, so what follows it is read as plain text."""
    assert find_placeholders(body) == expected
