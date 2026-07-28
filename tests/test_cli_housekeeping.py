"""Tests for the rename and sync commands."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_project,
    make_version,
    run_cli,
    setup_bot,
    write_prompt,
)

from promptverse.changelog import render_line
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


def test_rename_dry_run_prints_the_plan_and_moves_nothing(tmp_path: Path) -> None:
    """The plan shows the two paths."""
    project = setup_bot(tmp_path, two_versions())

    result = run_cli(project, "rename", "--name", "bot", "--to", "helper", "--dry-run")

    assert result.stdout == (
        "(dry run) renamed bot -> helper\n"
        "Planned changes:\n"
        "  rename prompts/bot -> prompts/helper\n"
    )
    assert (project / "prompts" / "bot").is_dir()


def test_sync_rewrites_a_stale_changelog(tmp_path: Path) -> None:
    """Acceptance for sync: the region is rebuilt from the version files."""
    project = setup_bot(tmp_path, two_versions(), active=SECOND)
    path = project / "prompts" / "bot" / "PROMPT.md"
    path.write_text(
        path.read_text().replace(render_line(two_versions()[1]), "stale line")
    )

    result = run_cli(project, "sync", "--name", "bot")

    assert (result.exit_code, result.stdout) == (0, "changelog updated\n")
    assert render_line(two_versions()[1]) in path.read_text()
    assert "stale line" not in path.read_text()


def test_sync_on_a_current_changelog_says_so_and_writes_nothing(tmp_path: Path) -> None:
    """Running it twice is the same as running it once."""
    project = setup_bot(tmp_path, two_versions(), active=SECOND)
    path = project / "prompts" / "bot" / "PROMPT.md"
    before = path.read_bytes()

    result = run_cli(project, "sync", "--name", "bot")

    assert (result.exit_code, result.stdout) == (0, "changelog up to date\n")
    assert path.read_bytes() == before


def test_sync_without_markers_warns_and_changes_nothing(tmp_path: Path) -> None:
    """The markers are never inserted."""
    project = setup_bot(tmp_path, two_versions())
    path = project / "prompts" / "bot" / "PROMPT.md"
    path.write_text("---\nname: bot\n---\n\nplain\n")

    result = run_cli(project, "sync", "--name", "bot")

    assert result.exit_code == 0
    assert result.stdout == "no changelog to update\n"
    assert result.stderr.startswith("warning[W_CHANGELOG_MARKERS]: ")
    assert path.read_text() == "---\nname: bot\n---\n\nplain\n"


def test_sync_refuses_a_prompt_with_a_broken_version_file(tmp_path: Path) -> None:
    """Regenerating would drop its line, so the load error stops the command."""
    project = setup_bot(tmp_path, two_versions())
    (project / "prompts" / "bot" / "20251210T000000Z.md").write_text("no front matter")

    result = run_cli(project, "sync", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_FRONTMATTER]" in result.stderr


def test_sync_needs_a_prompt_md(tmp_path: Path) -> None:
    """E_PROMPT_MD_MISSING."""
    project = setup_bot(tmp_path, two_versions())
    (project / "prompts" / "bot" / "PROMPT.md").unlink()

    result = run_cli(project, "sync", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_PROMPT_MD_MISSING]" in result.stderr


def test_sync_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path) -> None:
    """Only PROMPT.md would change."""
    project = setup_bot(tmp_path, two_versions(), active=SECOND)
    path = project / "prompts" / "bot" / "PROMPT.md"
    path.write_text(
        path.read_text().replace(render_line(two_versions()[1]), "stale line")
    )
    before = path.read_text()

    result = run_cli(project, "sync", "--name", "bot", "--dry-run")

    assert result.stdout == (
        "(dry run) changelog updated\n"
        "Planned changes:\n"
        "  change prompts/bot/PROMPT.md\n"
    )
    assert path.read_text() == before


def test_an_empty_project_has_nothing_to_rename(tmp_path: Path) -> None:
    """E_NAME_REQUIRED hints that there are no prompts."""
    result = run_cli(make_project(tmp_path), "rename", "--to", "x")

    assert result.exit_code == 1
    assert "error[E_NAME_REQUIRED]" in result.stderr
