"""Tests for the destroy command."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_version,
    run_cli,
    setup_bot,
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
