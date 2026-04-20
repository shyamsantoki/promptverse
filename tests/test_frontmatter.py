"""Tests for front matter parsing and writing."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import split_front_matter

SOURCE = "20251130T190234Z.md"


@pytest.mark.parametrize(
    ("text", "yaml_text", "body"),
    [
        ("---\ntype: fix\n---\n\nHello\n", "type: fix", "Hello\n"),
        ("---\ntype: fix\n---\n\nno final newline", "type: fix", "no final newline"),
        ("---\ntype: fix\n---\n\n", "type: fix", ""),
        ("---\na: 1\nb: 2\n---\n\nline 1\nline 2\n", "a: 1\nb: 2", "line 1\nline 2\n"),
        ("---\n---\n\nbody", "", "body"),
    ],
)
def test_split_front_matter_returns_yaml_text_and_verbatim_body(
    text: str, yaml_text: str, body: str
) -> None:
    """The body is everything after the blank separator line."""
    assert split_front_matter(text, SOURCE) == (yaml_text, body)


def test_split_front_matter_keeps_delimiter_lines_inside_the_body() -> None:
    """Only the first closing delimiter ends the front matter."""
    text = "---\ntype: fix\n---\n\nbefore\n---\nafter\n---\n"

    assert split_front_matter(text, SOURCE) == (
        "type: fix",
        "before\n---\nafter\n---\n",
    )


def test_split_front_matter_keeps_blank_lines_at_the_start_of_the_body() -> None:
    """Only one blank line is the separator, the rest belongs to the body."""
    assert split_front_matter("---\na: 1\n---\n\n\n\nbody", SOURCE)[1] == "\n\nbody"


def test_split_front_matter_tolerates_trailing_spaces_on_the_closing_line() -> None:
    """``---   `` closes the front matter."""
    assert split_front_matter("---\na: 1\n---  \t\n\nbody", SOURCE) == ("a: 1", "body")


def test_split_front_matter_strips_a_leading_bom() -> None:
    """A byte order mark before the opening delimiter is ignored."""
    assert split_front_matter("﻿---\na: 1\n---\n\nbody", SOURCE) == ("a: 1", "body")


def test_split_front_matter_gives_the_same_result_for_crlf_files() -> None:
    """Windows newlines are normalized before splitting."""
    lf_text = "---\na: 1\n---\n\nline 1\nline 2\n"

    assert split_front_matter(
        lf_text.replace("\n", "\r\n"), SOURCE
    ) == split_front_matter(lf_text, SOURCE)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "line 1 must be exactly '---'"),
        ("type: fix\n---\n\nbody", "line 1 must be exactly '---'"),
        ("--- \ntype: fix\n---\n\nbody", "line 1 must be exactly '---'"),
        ("\n---\ntype: fix\n---\n\nbody", "line 1 must be exactly '---'"),
        ("---\ntype: fix\n", "front matter is not closed by a '---' line"),
        ("---\ntype: fix\n----\n\nbody", "front matter is not closed by a '---' line"),
        ("---\ntype: fix\n---\nbody", "the line after the closing '---' must be empty"),
        ("---\ntype: fix\n---\n", "the line after the closing '---' must be empty"),
        ("---\ntype: fix\n---", "the line after the closing '---' must be empty"),
    ],
)
def test_split_front_matter_rejects_broken_files(text: str, reason: str) -> None:
    """Missing delimiters or separator raise E_FRONTMATTER naming the file."""
    with pytest.raises(PromptverseError) as caught:
        split_front_matter(text, SOURCE)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.FRONTMATTER,
        f"{SOURCE}: {reason}",
    )
