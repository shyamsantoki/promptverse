"""Tests for name, tag and target resolution."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.resolve import validate_name, validate_tag_name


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


@pytest.mark.parametrize("tag", ["prod", "staging", "v1", "release-2", "a", "a" * 32])
def test_validate_tag_name_accepts_tags(tag: str) -> None:
    """Tags start with a letter and use lower case letters, digits, _ and -."""
    assert validate_tag_name(tag) == tag


@pytest.mark.parametrize(
    "tag",
    [
        "",
        "1prod",
        "20250101",
        "_x",
        "-x",
        "Prod",
        "a.b",
        "a b",
        "a/b",
        "a" * 33,
        "prod\n",
    ],
)
def test_validate_tag_name_rejects_names_that_could_be_mistaken_for_ids(
    tag: str,
) -> None:
    """A leading digit, upper case, punctuation or a long name fails."""
    with pytest.raises(PromptverseError) as caught:
        validate_tag_name(tag)

    assert caught.value.code is ErrorCode.TAGS_FORMAT
    assert caught.value.message == f"'{tag}' is not a valid tag name"


@pytest.mark.parametrize("tag", ["head", "base", "current", "latest", "root"])
def test_validate_tag_name_rejects_reserved_words(tag: str) -> None:
    """Words that mean something as a target cannot be tags."""
    with pytest.raises(PromptverseError) as caught:
        validate_tag_name(tag)

    assert caught.value.code is ErrorCode.TAGS_FORMAT
    assert caught.value.message == f"'{tag}' is reserved and cannot be used as a tag"
    assert caught.value.hints == ("reserved words: base, current, head, latest, root",)
