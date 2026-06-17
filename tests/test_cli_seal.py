"""Tests for the seal command."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    bot_file,
    make_version,
    run_cli,
    setup_bot,
)

SEALED_NOW = "20251201T100000Z"


def test_seal_locks_a_draft_without_activating_it(tmp_path: Path) -> None:
    """The version file gets its hash and time, and VERSION stays empty."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "seal", "--version", FIRST, "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == f"seal: {FIRST} (sealed)\n"
    assert f"sealed_at: {SEALED_NOW}\n" in bot_file(project, f"{FIRST}.md")
    assert bot_file(project, "VERSION") == ""


def test_seal_accepts_a_prefix_a_file_name_and_a_tag(tmp_path: Path) -> None:
    """Any plain target works."""
    versions = [
        make_version(FIRST, None, body="One\n"),
        make_version(SECOND, FIRST, body="Two\n"),
    ]
    project = setup_bot(tmp_path, versions, tags={"next": SECOND})

    by_prefix = run_cli(project, "seal", "--version", "20251130", "--name", "bot")
    by_name = run_cli(project, "seal", "--version", f"{FIRST}.md", "--name", "bot")
    by_tag = run_cli(project, "seal", "--version", "next", "--name", "bot")

    assert by_prefix.stdout == f"seal: {FIRST} (sealed)\n"
    assert by_name.stdout == f"seal: {FIRST} is already sealed\n"
    assert by_tag.stdout == f"seal: {SECOND} (sealed)\n"
