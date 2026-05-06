"""Tests for the PROMPT.md changelog region."""

import pytest

from promptverse.changelog import (
    END_MARKER,
    START_MARKER,
    render_changelog,
    render_line,
    replace_region,
    update_changelog,
)
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.model import Version


def make_version(
    version_id: str, parent: str | None, type_: str, message: str
) -> Version:
    """Build a minimal version for changelog tests."""
    return Version(
        id=version_id, type=type_, message=message, parent=parent, body="text\n"
    )


def test_render_line_for_a_root_uses_root_as_the_parent() -> None:
    """The first version is written as ``ROOT -> id``."""
    root = make_version("20251130T190234Z", None, "initial", "Initial version")

    assert render_line(root) == (
        "ROOT -> 20251130T190234Z (2025-11-30 19:02 UTC) [initial]: Initial version"
    )


def test_render_line_for_a_child_names_its_parent() -> None:
    """A later version shows the ID it was derived from."""
    child = make_version("20251201T101500Z", "20251130T190234Z", "fix", "added example")

    assert render_line(child) == (
        "20251130T190234Z -> 20251201T101500Z "
        "(2025-12-01 10:15 UTC) [fix]: added example"
    )


def test_render_line_drops_the_seconds_from_the_time() -> None:
    """Only hours and minutes are shown, and the seconds are truncated."""
    version = make_version("20250102T030459Z", None, "initial", "m")

    assert "(2025-01-02 03:04 UTC)" in render_line(version)


ROOT = make_version("20251130T190234Z", None, "initial", "Initial version")
FIX = make_version("20251201T101500Z", "20251130T190234Z", "fix", "added example")
BRANCH = make_version(
    "20251202T140000Z", "20251130T190234Z", "refactor", "tightened wording"
)


def test_render_changelog_has_one_line_per_version_in_id_order() -> None:
    """Input order does not matter, the oldest ID comes first."""
    result = render_changelog([BRANCH, ROOT, FIX])

    assert result.split("\n") == [
        render_line(ROOT),
        render_line(FIX),
        render_line(BRANCH),
    ]


def test_render_changelog_has_no_trailing_newline() -> None:
    """The caller decides how to place the text between the markers."""
    assert not render_changelog([ROOT]).endswith("\n")


def test_render_changelog_is_empty_without_versions() -> None:
    """No versions means no lines."""
    assert render_changelog([]) == ""


EMPTY_REGION = f"Notes before\n\n{START_MARKER}\n{END_MARKER}\n\nNotes after\n"


def test_replace_region_fills_an_empty_region() -> None:
    """The lines go on their own lines between the markers."""
    result = replace_region(EMPTY_REGION, "line one\nline two")

    assert result == (
        f"Notes before\n\n{START_MARKER}\nline one\nline two\n{END_MARKER}\n"
        "\nNotes after\n"
    )


def test_replace_region_replaces_old_lines_and_keeps_the_text_around() -> None:
    """Whatever was between the markers is dropped, the rest is untouched."""
    old = f"before\n{START_MARKER}\nstale\nlines\n{END_MARKER}\nafter\n"

    assert (
        replace_region(old, "new")
        == f"before\n{START_MARKER}\nnew\n{END_MARKER}\nafter\n"
    )


def test_replace_region_with_no_content_leaves_the_markers_adjacent() -> None:
    """A prompt with no versions has an empty region."""
    old = f"{START_MARKER}\nstale\n{END_MARKER}\n"

    assert replace_region(old, "") == f"{START_MARKER}\n{END_MARKER}\n"


def test_replace_region_is_idempotent() -> None:
    """Writing the same lines twice changes nothing the second time."""
    once = replace_region(EMPTY_REGION, "a\nb")

    assert once is not None
    assert replace_region(once, "a\nb") == once


@pytest.mark.parametrize(
    "text",
    [
        "no markers at all\n",
        f"{START_MARKER}\nonly a start\n",
        f"only an end\n{END_MARKER}\n",
        f"{END_MARKER}\nreversed\n{START_MARKER}\n",
        f"{START_MARKER}\n{START_MARKER}\n{END_MARKER}\n",
        f"{START_MARKER}\n{END_MARKER}\n{END_MARKER}\n",
    ],
)
def test_replace_region_returns_none_when_the_markers_are_not_usable(text: str) -> None:
    """Missing, repeated or reversed markers mean the text is left alone."""
    assert replace_region(text, "line") is None


SOURCE = "PROMPT.md"
FRONT_MATTER = "---\nname: user onboarding\npurpose: Asks the user questions.\n---\n\n"
PROMPT_MD = f"{FRONT_MATTER}Intro text\n\n{START_MARKER}\n{END_MARKER}\n\nOutro text\n"


def test_update_changelog_fills_the_region_and_keeps_everything_else() -> None:
    """Front matter and the text around the markers come through unchanged."""
    result = update_changelog(PROMPT_MD, [ROOT, FIX], SOURCE)

    assert result == (
        f"{FRONT_MATTER}Intro text\n\n{START_MARKER}\n"
        f"{render_line(ROOT)}\n{render_line(FIX)}\n"
        f"{END_MARKER}\n\nOutro text\n"
    )


def test_update_changelog_is_idempotent() -> None:
    """Running it on its own output changes nothing."""
    once = update_changelog(PROMPT_MD, [ROOT, FIX], SOURCE)

    assert once is not None
    assert update_changelog(once, [ROOT, FIX], SOURCE) == once


def test_update_changelog_ignores_markers_mentioned_in_the_front_matter() -> None:
    """Only the body is searched, so a marker inside a field is just text."""
    front = f"---\npurpose: wraps {START_MARKER} in docs\n---\n\n"
    text = f"{front}{START_MARKER}\n{END_MARKER}\n"

    result = update_changelog(text, [ROOT], SOURCE)

    assert result == f"{front}{START_MARKER}\n{render_line(ROOT)}\n{END_MARKER}\n"


def test_update_changelog_writes_lf_newlines_and_drops_a_bom() -> None:
    """A file saved with CRLF and a BOM is written back clean."""
    text = "\ufeff" + PROMPT_MD.replace("\n", "\r\n")

    result = update_changelog(text, [ROOT], SOURCE)

    assert result is not None
    assert "\r" not in result
    assert not result.startswith("\ufeff")


def test_update_changelog_returns_none_when_the_markers_are_missing() -> None:
    """The caller warns, and nothing is inserted."""
    assert update_changelog(f"{FRONT_MATTER}No markers here\n", [ROOT], SOURCE) is None


def test_update_changelog_rejects_broken_front_matter() -> None:
    """A file that does not start with the delimiter is E_FRONTMATTER."""
    with pytest.raises(PromptverseError) as caught:
        update_changelog(f"{START_MARKER}\n{END_MARKER}\n", [ROOT], SOURCE)

    assert caught.value.code is ErrorCode.FRONTMATTER
    assert caught.value.message == "PROMPT.md: line 1 must be exactly '---'"
