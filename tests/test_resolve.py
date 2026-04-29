"""Tests for name, tag and target resolution."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import build_graph
from promptverse.model import Version
from promptverse.resolve import resolve_target, validate_name, validate_tag_name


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


ROOT_ID = "20250101T000000Z"
FIX_ID = "20250102T090000Z"
FEATURE_ID = "20250102T093000Z"
LATE_ID = "20250215T120000Z"


def make_version(version_id: str, parent: str | None, message: str) -> Version:
    """Build a minimal version for resolution tests."""
    return Version(
        id=version_id,
        type="initial" if parent is None else "fix",
        message=message,
        parent=parent,
        body="text\n",
    )


GRAPH = build_graph(
    [
        make_version(ROOT_ID, None, "Initial version"),
        make_version(FIX_ID, ROOT_ID, "added example"),
        make_version(FEATURE_ID, ROOT_ID, "support follow-ups"),
        make_version(LATE_ID, FIX_ID, "tightened wording"),
    ]
)
TAGS = {"prod": FIX_ID, "stale": "20240101T000000Z"}


@pytest.mark.parametrize("token", [FIX_ID, f"{FIX_ID}.md"])
def test_resolve_target_accepts_an_exact_id_or_a_pasted_file_name(token: str) -> None:
    """A trailing .md is dropped, so a name copied from a listing works."""
    assert resolve_target(GRAPH, TAGS, token) == FIX_ID


def test_resolve_target_follows_a_tag() -> None:
    """A tag resolves to the version it points at."""
    assert resolve_target(GRAPH, TAGS, "prod") == FIX_ID


@pytest.mark.parametrize(
    ("prefix", "expected"),
    [("20250102T0900", FIX_ID), ("20250215", LATE_ID), (f"{ROOT_ID[:12]}.md", ROOT_ID)],
)
def test_resolve_target_accepts_a_unique_prefix(prefix: str, expected: str) -> None:
    """A prefix that matches one version resolves to it."""
    assert resolve_target(GRAPH, TAGS, prefix) == expected
