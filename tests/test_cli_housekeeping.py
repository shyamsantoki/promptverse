"""Tests for the rename and sync commands."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_version,
    run_cli,
    setup_bot,
    write_prompt,
)

from promptverse.model import Version
from promptverse.store import read_prompt
from promptverse.validate import validate_prompt


def two_versions() -> list[Version]:
    """Build a sealed root and a sealed child."""
    return [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
    ]


def test_rename_moves_the_directory_and_warns_about_references(tmp_path: Path) -> None:
    """The warning is on stderr and the report on stdout."""
    project = setup_bot(tmp_path, two_versions(), active=SECOND)

    result = run_cli(project, "rename", "--name", "bot", "--to", "helper")

    assert result.exit_code == 0
    assert result.stdout == "renamed bot -> helper\n"
    assert (
        result.stderr
        == "warning: code and config that refer to 'bot' must be updated\n"
    )
    assert not (project / "prompts" / "bot").exists()
    assert (project / "prompts" / "helper" / "VERSION").read_text() == f"{SECOND}\n"


def test_rename_leaves_the_contents_untouched(tmp_path: Path) -> None:
    """No file inside is rewritten, so the prompt still validates clean."""
    project = setup_bot(tmp_path, two_versions(), active=SECOND, tags={"prod": SECOND})
    before = {p.name: p.read_bytes() for p in (project / "prompts" / "bot").iterdir()}

    run_cli(project, "rename", "--name", "bot", "--to", "helper")
    after = {p.name: p.read_bytes() for p in (project / "prompts" / "helper").iterdir()}

    assert after == before
    assert validate_prompt(read_prompt(project / "prompts", "helper")) == []


def test_rename_refuses_a_name_that_is_taken(tmp_path: Path) -> None:
    """E_PROMPT_EXISTS, and nothing moves."""
    project = setup_bot(tmp_path, two_versions())
    write_prompt(project / "prompts", "other", two_versions())

    result = run_cli(project, "rename", "--name", "bot", "--to", "other")

    assert result.exit_code == 1
    assert (
        "error[E_PROMPT_EXISTS]: a prompt named 'other' already exists" in result.stderr
    )
    assert (project / "prompts" / "bot").is_dir()


def test_rename_refuses_an_invalid_new_name(tmp_path: Path) -> None:
    """E_BAD_NAME, and a path-like name never reaches the disk."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(project, "rename", "--name", "bot", "--to", "../escape")

    assert result.exit_code == 1
    assert "error[E_BAD_NAME]" in result.stderr
    assert not (tmp_path / "escape").exists()


def test_rename_reports_a_prompt_that_does_not_exist(tmp_path: Path) -> None:
    """E_PROMPT_NOT_FOUND lists the existing prompts."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(project, "rename", "--name", "nope", "--to", "x")

    assert result.exit_code == 1
    assert "error[E_PROMPT_NOT_FOUND]: no prompt named 'nope'" in result.stderr
    assert "hint: existing prompts: bot" in result.stderr


def test_rename_needs_the_to_option_when_it_cannot_ask(tmp_path: Path) -> None:
    """E_MISSING_OPTION names the flag."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(project, "rename", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_MISSING_OPTION]: missing required option --to" in result.stderr


def test_rename_asks_for_the_new_name_on_a_terminal(tmp_path: Path) -> None:
    """The answer is used."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(
        project, "rename", "--name", "bot", interactive=True, answers="helper\n"
    )

    assert result.exit_code == 0
    assert (project / "prompts" / "helper").is_dir()
