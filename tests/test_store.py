"""Tests for reading prompt directories and applying plans."""

import pytest

from promptverse.store import EntryKind, classify_name


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("20251130T190234Z.md", EntryKind.VERSION),
        ("20240229T000000Z.md", EntryKind.VERSION),
        ("PROMPT.md", EntryKind.PROMPT_MD),
        ("VERSION", EntryKind.ACTIVE),
        ("TAGS", EntryKind.TAGS),
        (".promptverse-tmp-ab12cd34", EntryKind.TEMP),
        (".promptverse-bak-ab12cd34", EntryKind.TEMP),
        ("20251139T190234Z.md", EntryKind.BAD_VERSION_ID),
        ("20250230T000000Z.md", EntryKind.BAD_VERSION_ID),
        ("20251130T250000Z.md", EntryKind.BAD_VERSION_ID),
    ],
)
def test_classify_name_recognizes_the_files_of_a_prompt(
    name: str, kind: EntryKind
) -> None:
    """Known names, version files and look-alike IDs each get their own kind."""
    assert classify_name(name) is kind


@pytest.mark.parametrize(
    "name",
    [
        "notes.txt",
        "20251130T190234Z",
        "20251130T190234Z.txt",
        "20251130T190234Z.md.bak",
        "20251130T190234z.md",
        "2025113T190234Z.md",
        ".md",
        "prompt.md",
        "version",
        "TAGS.txt",
        ".promptverse-other",
        ".DS_Store",
        "",
    ],
)
def test_classify_name_treats_everything_else_as_stray(name: str) -> None:
    """Near misses and unrelated files are stray, so validate can warn about them."""
    assert classify_name(name) is EntryKind.STRAY
