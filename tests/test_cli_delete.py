"""Tests for the delete command."""

from pathlib import Path

import pytest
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
    assert "type: initial\n" in bot_file(project, f"{SECOND}.md")
    assert "[initial]" in bot_file(project, "PROMPT.md")
    assert bot_file(project, "VERSION") == f"{SECOND}\n"


def test_delete_a_root_with_two_children_is_refused(tmp_path: Path) -> None:
    """Acceptance criterion 17: E_ROOT_HAS_BRANCHES, and nothing changes."""
    versions = [*line()[:2], make_version(FOURTH, FIRST, body="Other\n", sealed=True)]
    project = setup_bot(tmp_path, versions)

    result = run_cli(project, "delete", "--name", "bot", "--version", FIRST, "--yes")

    assert result.exit_code == 1
    assert "error[E_ROOT_HAS_BRANCHES]" in result.stderr
    assert exists(project, FIRST)


def test_delete_the_active_version_moves_version_to_the_nearest_sealed_ancestor(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 18."""
    project = setup_bot(tmp_path, line(), active=THIRD)

    result = run_cli(project, "delete", "--name", "bot", "--version", THIRD, "--yes")

    assert bot_file(project, "VERSION") == f"{SECOND}\n"
    assert f"VERSION: {THIRD} -> {SECOND}" in result.stdout


def test_delete_the_only_sealed_active_ancestor_empties_version(tmp_path: Path) -> None:
    """With no sealed ancestor left, VERSION is cleared."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST),
    ]
    project = setup_bot(tmp_path, versions, active=FIRST)

    run_cli(project, "delete", "--name", "bot", "--version", FIRST, "--yes")

    assert bot_file(project, "VERSION") == ""


def test_delete_cascade_removes_the_subtree_and_its_tags_and_reports_them(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 19."""
    versions = [*line(), make_version(FOURTH, THIRD, body="Four\n", sealed=True)]
    project = setup_bot(
        tmp_path, versions, active=FOURTH, tags={"gone": FOURTH, "kept": FIRST}
    )

    result = run_cli(
        project, "delete", "--name", "bot", "--version", SECOND, "--cascade", "--yes"
    )

    assert result.stdout.startswith("deleted 3 versions\n")
    assert f"  remove tag gone (was {FOURTH})" in result.stdout
    assert [exists(project, v) for v in (SECOND, THIRD, FOURTH)] == [False] * 3
    assert bot_file(project, "TAGS") == f"kept {FIRST}\n"
    assert bot_file(project, "VERSION") == f"{FIRST}\n"


def test_delete_cascade_on_the_root_points_at_destroy(tmp_path: Path) -> None:
    """E_ROOT_CASCADE."""
    project = setup_bot(tmp_path, line())

    result = run_cli(
        project, "delete", "--name", "bot", "--version", FIRST, "--cascade", "--yes"
    )

    assert result.exit_code == 1
    assert "error[E_ROOT_CASCADE]" in result.stderr
    assert "prompt destroy" in result.stderr


def test_delete_the_only_version_points_at_destroy(tmp_path: Path) -> None:
    """Acceptance criterion 20: E_LAST_VERSION."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, sealed=True)])

    result = run_cli(project, "delete", "--name", "bot", "--version", FIRST, "--yes")

    assert result.exit_code == 1
    assert (
        "error[E_LAST_VERSION]: this is the only version of the prompt" in result.stderr
    )
    assert exists(project, FIRST)


def test_delete_without_yes_and_without_a_terminal_shows_the_plan_and_stops(
    tmp_path: Path,
) -> None:
    """E_CONFIRMATION_REQUIRED lists what would happen, plus the undo warning."""
    project = setup_bot(tmp_path, line(), tags={"old": SECOND})

    result = run_cli(project, "delete", "--name", "bot", "--version", SECOND)

    assert result.exit_code == 1
    assert "error[E_CONFIRMATION_REQUIRED]" in result.stderr
    assert f"hint:   delete prompts/bot/{SECOND}.md" in result.stderr
    assert f"hint:   remove tag old (was {SECOND})" in result.stderr
    assert "hint: this cannot be undone, except through git" in result.stderr
    assert exists(project, SECOND)


@pytest.mark.parametrize(
    ("answer", "deleted"), [("y\n", True), ("n\n", False), ("\n", False)]
)
def test_delete_asks_on_a_terminal_and_only_a_yes_goes_ahead(
    tmp_path: Path, answer: str, deleted: bool
) -> None:
    """The default answer is no."""
    project = setup_bot(tmp_path, line())

    result = run_cli(
        project,
        "delete",
        "--name",
        "bot",
        "--version",
        SECOND,
        interactive=True,
        answers=answer,
    )

    assert (result.exit_code == 0) is deleted
    assert exists(project, SECOND) is not deleted
    assert "this cannot be undone, except through git" in result.stderr


def test_delete_dry_run_prints_the_plan_and_changes_nothing(tmp_path: Path) -> None:
    """No confirmation is needed for a dry run."""
    project = setup_bot(tmp_path, line(), active=THIRD)

    result = run_cli(
        project, "delete", "--name", "bot", "--version", SECOND, "--dry-run"
    )

    assert result.exit_code == 0
    assert result.stdout.startswith(f"(dry run) deleted {SECOND}\nPlanned changes:\n")
    assert f"  delete prompts/bot/{SECOND}.md\n" in result.stdout
    assert exists(project, SECOND)


def test_delete_quiet_prints_nothing(tmp_path: Path) -> None:
    """-q hides the report but still deletes."""
    project = setup_bot(tmp_path, line())

    result = run_cli(
        project, "delete", "--name", "bot", "--version", SECOND, "--yes", "-q"
    )

    assert (result.exit_code, result.stdout) == (0, "")
    assert not exists(project, SECOND)


def test_delete_needs_the_version_option_when_it_cannot_ask(tmp_path: Path) -> None:
    """E_MISSING_OPTION names the flag."""
    result = run_cli(setup_bot(tmp_path, line()), "delete", "--name", "bot", "--yes")

    assert result.exit_code == 1
    assert "error[E_MISSING_OPTION]: missing required option --version" in result.stderr


def test_delete_accepts_a_prefix_or_a_tag_as_the_target(tmp_path: Path) -> None:
    """Plain targets work."""
    project = setup_bot(tmp_path, line(), tags={"bad": THIRD})

    by_prefix = run_cli(
        project, "delete", "--name", "bot", "--version", "20251202", "--yes"
    )

    assert by_prefix.stdout.startswith(f"deleted {THIRD}")


def test_delete_reports_an_unknown_version(tmp_path: Path) -> None:
    """E_VERSION_NOT_FOUND."""
    result = run_cli(
        setup_bot(tmp_path, line()),
        "delete",
        "--name",
        "bot",
        "--version",
        "nothing",
        "--yes",
    )

    assert result.exit_code == 1
    assert "error[E_VERSION_NOT_FOUND]" in result.stderr
