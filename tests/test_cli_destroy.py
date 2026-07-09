"""Tests for the destroy command."""

from pathlib import Path

import pytest
from builders import (
    FIRST,
    SECOND,
    make_version,
    run_cli,
    setup_bot,
    write_prompt,
)

from promptverse.model import Version


def two_versions() -> list[Version]:
    """Build a sealed root and a sealed child."""
    return [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
    ]


def bot_dir(project: Path) -> Path:
    """Return the directory of the bot prompt."""
    return project / "prompts" / "bot"


def test_destroy_with_yes_removes_the_directory_and_reminds_about_git(
    tmp_path: Path,
) -> None:
    """The report names the prompt and says git still has the files."""
    project = setup_bot(tmp_path, two_versions(), active=SECOND)

    result = run_cli(project, "destroy", "--name", "bot", "--yes")

    assert (result.exit_code, result.stderr) == (0, "")
    assert (
        result.stdout == "destroyed bot\nnote: git history still contains the files\n"
    )
    assert not bot_dir(project).exists()
    assert (project / "prompts").is_dir()


def test_destroy_always_needs_the_name_even_for_a_single_prompt(tmp_path: Path) -> None:
    """E_NAME_REQUIRED on a terminal or not, and nothing is removed."""
    project = setup_bot(tmp_path, two_versions())

    plain = run_cli(project, "destroy", "--yes")
    on_terminal = run_cli(project, "destroy", "--yes", interactive=True)

    assert plain.exit_code == on_terminal.exit_code == 1
    assert "error[E_NAME_REQUIRED]" in plain.stderr
    assert "hint: prompts: bot" in on_terminal.stderr
    assert bot_dir(project).is_dir()


def test_destroy_without_yes_and_without_a_terminal_lists_the_files_and_stops(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 20: E_CONFIRMATION_REQUIRED, nothing removed."""
    project = setup_bot(tmp_path, two_versions())
    (bot_dir(project) / "notes.txt").write_text("mine")

    result = run_cli(project, "destroy", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_CONFIRMATION_REQUIRED]: this needs confirmation" in result.stderr
    assert "hint:   delete directory prompts/bot" in result.stderr
    assert f"hint:   file {FIRST}.md" in result.stderr
    assert "hint:   file notes.txt (not managed by promptverse)" in result.stderr
    assert "hint: pass --yes to go ahead" in result.stderr
    assert bot_dir(project).is_dir()


@pytest.mark.parametrize(
    ("typed", "removed"), [("bot\n", True), ("Bot\n", False), ("\n", False)]
)
def test_destroy_on_a_terminal_needs_the_exact_name_typed(
    tmp_path: Path, typed: str, removed: bool
) -> None:
    """Anything but the prompt's name leaves the prompt alone."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(
        project, "destroy", "--name", "bot", interactive=True, answers=typed
    )

    assert (result.exit_code == 0) is removed
    assert bot_dir(project).exists() is not removed
    assert "Type the prompt name (bot) to confirm" in result.stdout


def test_destroy_dry_run_prints_the_plan_and_removes_nothing(tmp_path: Path) -> None:
    """No confirmation is needed, and the directory stays."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(project, "destroy", "--name", "bot", "--dry-run")

    assert result.exit_code == 0
    assert result.stdout.startswith(
        "destroyed bot\nPlanned changes:\n  delete directory prompts/bot\n"
    )
    assert bot_dir(project).is_dir()


def test_destroy_quiet_prints_nothing(tmp_path: Path) -> None:
    """-q hides the report but still removes the prompt."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(project, "destroy", "--name", "bot", "--yes", "-q")

    assert (result.exit_code, result.stdout) == (0, "")
    assert not bot_dir(project).exists()


def test_destroy_leaves_other_prompts_alone(tmp_path: Path) -> None:
    """Only the named directory goes."""
    project = setup_bot(tmp_path, two_versions())
    write_prompt(project / "prompts", "other", two_versions())

    run_cli(project, "destroy", "--name", "bot", "--yes")

    assert (project / "prompts" / "other" / "PROMPT.md").is_file()
