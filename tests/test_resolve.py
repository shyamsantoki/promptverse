"""Tests for name, tag and target resolution."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.resolve import validate_name


@pytest.mark.parametrize(
    "name",
    ["user_onboarding", "a", "0", "support-bot", "v2_prompt", "a" * 64],
)
def test_validate_name_accepts_slugs(name: str) -> None:
    """Lower case letters, digits, underscores and hyphens are fine."""
    assert validate_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        "A",
        "Upper",
        "_leading",
        "-leading",
        ".hidden",
        "a.b",
        "a b",
        "a/b",
        "..",
        "../x",
        "a\\b",
        "a" * 65,
        "name\n",
        "café",
    ],
)
def test_validate_name_rejects_anything_that_could_reach_a_path(name: str) -> None:
    """Dots, slashes, spaces, upper case, a trailing newline and long names fail."""
    with pytest.raises(PromptverseError) as caught:
        validate_name(name)

    assert caught.value.code is ErrorCode.BAD_NAME
    assert caught.value.message == f"'{name}' is not a valid prompt name"
