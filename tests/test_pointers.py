"""Tests for the VERSION and TAGS file formats."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.pointers import parse_active, parse_tags, render_active, render_tags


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


FIRST = "20251130T190234Z"
SECOND = "20251201T101500Z"


def test_parse_tags_reads_one_tag_per_line() -> None:
    """Each line maps a tag to a version ID."""
    assert parse_tags(f"prod {SECOND}\nstaging {FIRST}\n") == {
        "prod": SECOND,
        "staging": FIRST,
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", {}),
        ("\n", {}),
        ("  \n\n", {}),
        (f"\nprod {FIRST}\n\n", {"prod": FIRST}),
    ],
)
def test_parse_tags_ignores_blank_lines(text: str, expected: dict[str, str]) -> None:
    """Blank lines carry no tags, and there are no comments."""
    assert parse_tags(text) == expected


def test_parse_tags_accepts_crlf_and_a_missing_final_newline() -> None:
    """Line endings and the last newline do not matter."""
    assert parse_tags(f"a {FIRST}\r\nb {SECOND}") == {"a": FIRST, "b": SECOND}


@pytest.mark.parametrize(
    ("text", "line", "problem"),
    [
        (f"prod{FIRST}\n", 1, "expected '<tag> <version-id>' with one space"),
        (f"prod  {FIRST}\n", 1, "expected '<tag> <version-id>' with one space"),
        (f"prod {FIRST} extra\n", 1, "expected '<tag> <version-id>' with one space"),
        (f" prod {FIRST}\n", 1, "expected '<tag> <version-id>' with one space"),
        (f"prod\t{FIRST}\n", 1, "expected '<tag> <version-id>' with one space"),
        (f"ok {FIRST}\nBad {FIRST}\n", 2, "'Bad' is not a valid tag name"),
        (f"head {FIRST}\n", 1, "'head' is reserved and cannot be used as a tag"),
        ("prod 20251139T190234Z\n", 1, "'20251139T190234Z' is not a valid version ID"),
        ("prod yesterday\n", 1, "'yesterday' is not a valid version ID"),
        (f"prod {FIRST}\nprod {SECOND}\n", 2, "tag 'prod' appears twice"),
    ],
)
def test_parse_tags_rejects_bad_lines_and_names_the_line(
    text: str, line: int, problem: str
) -> None:
    """A malformed line, bad tag or ID, or a repeated tag raises E_TAGS_FORMAT."""
    with pytest.raises(PromptverseError) as caught:
        parse_tags(text)

    assert caught.value.code is ErrorCode.TAGS_FORMAT
    assert caught.value.message == f"TAGS:{line}: {problem}"


def test_parse_tags_uses_the_given_source_in_messages() -> None:
    """The caller can name the file."""
    with pytest.raises(PromptverseError) as caught:
        parse_tags("x\n", source="onboarding/TAGS")

    assert caught.value.message.startswith("onboarding/TAGS:1: ")


def test_render_tags_sorts_by_tag_with_one_line_each() -> None:
    """Output is deterministic, whatever order the tags were added in."""
    assert (
        render_tags({"staging": FIRST, "prod": SECOND})
        == f"prod {SECOND}\nstaging {FIRST}\n"
    )


def test_render_tags_is_empty_without_tags() -> None:
    """No tags means no text, and the file is removed."""
    assert render_tags({}) == ""


def test_tags_survive_a_write_and_read() -> None:
    """Rendering and parsing are inverses."""
    tags = {"prod": SECOND, "staging": FIRST, "v1": FIRST}

    assert parse_tags(render_tags(tags)) == tags
