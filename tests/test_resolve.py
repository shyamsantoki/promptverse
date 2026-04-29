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


def test_resolve_target_lists_candidates_for_an_ambiguous_prefix() -> None:
    """Several matches raise E_AMBIGUOUS_TARGET and describe each one."""
    with pytest.raises(PromptverseError) as caught:
        resolve_target(GRAPH, TAGS, "2025010")

    assert caught.value.code is ErrorCode.AMBIGUOUS_TARGET
    assert caught.value.message == "'2025010' matches 3 versions"
    assert caught.value.hints == (
        f"{ROOT_ID} [initial] Initial version",
        f"{FIX_ID} [fix] added example",
        f"{FEATURE_ID} [fix] support follow-ups",
    )


def test_resolve_target_lists_at_most_ten_candidates() -> None:
    """A prefix that matches many versions shows ten and counts the rest."""
    ids = [f"202501{day:02d}T000000Z" for day in range(1, 13)]
    graph = build_graph(
        [make_version(ids[0], None, "first")]
        + [make_version(vid, ids[0], "next") for vid in ids[1:]]
    )

    with pytest.raises(PromptverseError) as caught:
        resolve_target(graph, {}, "202501")

    assert caught.value.message == "'202501' matches 12 versions"
    assert len(caught.value.hints) == 11
    assert caught.value.hints[-1] == "and 2 more"


def test_resolve_target_reports_a_tag_that_points_at_a_missing_version() -> None:
    """A stale tag raises E_TAG_MISSING and says how to remove it."""
    with pytest.raises(PromptverseError) as caught:
        resolve_target(GRAPH, TAGS, "stale")

    assert caught.value.code is ErrorCode.TAG_MISSING
    assert (
        caught.value.message
        == "tag 'stale' points at 20240101T000000Z, which does not exist"
    )
    assert caught.value.hints == ("remove it with: prompt tag rm stale",)


@pytest.mark.parametrize(
    "token",
    [
        "",
        "nothing",
        "20240301",
        "../../x",
        "/etc/passwd",
        "..",
        f"{FIX_ID}/../x",
        "Prod",
    ],
)
def test_resolve_target_reports_unknown_targets_without_touching_paths(
    token: str,
) -> None:
    """Anything that matches no ID, tag or prefix is E_VERSION_NOT_FOUND."""
    with pytest.raises(PromptverseError) as caught:
        resolve_target(GRAPH, TAGS, token)

    assert caught.value.code is ErrorCode.VERSION_NOT_FOUND
    assert caught.value.message == f"no version matches '{token}'"


def test_resolve_target_does_not_treat_an_empty_token_as_a_prefix_of_everything() -> (
    None
):
    """An empty string must not match every version."""
    with pytest.raises(PromptverseError) as caught:
        resolve_target(GRAPH, {}, ".md")

    assert caught.value.code is ErrorCode.VERSION_NOT_FOUND
