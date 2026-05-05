"""Tests for the PROMPT.md changelog region."""

from promptverse.changelog import render_changelog, render_line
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
