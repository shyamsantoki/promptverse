"""Tests for the delete command."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    THIRD,
    bot_file,
    make_version,
    run_cli,
    setup_bot,
)

from promptverse.model import Version
from promptverse.store import read_prompt
from promptverse.validate import validate_prompt

FOURTH = "20251203T090000Z"


def line() -> list[Version]:
    """Build a straight line A, B, C, all sealed."""
    return [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version(THIRD, SECOND, body="Three\n", sealed=True),
    ]


def exists(project: Path, version_id: str) -> bool:
    """Tell whether a version file of the bot prompt exists."""
    return (project / "prompts" / "bot" / f"{version_id}.md").exists()


def test_delete_a_middle_version_reparents_its_child_and_keeps_the_seal(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 16, through the command."""
    project = setup_bot(tmp_path, line(), active=THIRD)

    result = run_cli(project, "delete", "--name", "bot", "--version", SECOND, "--yes")

    assert (result.exit_code, result.stderr) == (0, "")
    assert (
        result.stdout == f"deleted {SECOND}\n  parent of {THIRD}: {SECOND} -> {FIRST}\n"
    )
    assert not exists(project, SECOND)
    assert f"parent: {FIRST}\n" in bot_file(project, f"{THIRD}.md")
    assert validate_prompt(read_prompt(project / "prompts", "bot")) == []


def test_delete_a_root_with_one_child_promotes_the_child(tmp_path: Path) -> None:
    """Acceptance criterion 17: the child becomes the root."""
    project = setup_bot(tmp_path, line()[:2], active=SECOND)

    result = run_cli(project, "delete", "--name", "bot", "--version", FIRST, "--yes")

    assert result.exit_code == 0
    assert "parent: ROOT\n" in bot_file(project, f"{SECOND}.md")
    assert bot_file(project, "VERSION") == f"{SECOND}\n"


def test_delete_a_root_with_two_children_is_refused(tmp_path: Path) -> None:
    """Acceptance criterion 17: E_ROOT_HAS_BRANCHES, and nothing changes."""
    versions = [*line()[:2], make_version(FOURTH, FIRST, body="Other\n", sealed=True)]
    project = setup_bot(tmp_path, versions)

    result = run_cli(project, "delete", "--name", "bot", "--version", FIRST, "--yes")

    assert result.exit_code == 1
    assert "error[E_ROOT_HAS_BRANCHES]" in result.stderr
    assert exists(project, FIRST)
