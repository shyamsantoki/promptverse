"""Tests for the upgrade command."""

from pathlib import Path

from builders import (
    FIRST,
    make_environment,
    make_project,
    make_version,
    write_prompt,
)
from click.testing import CliRunner, Result

from promptverse.cli import main
from promptverse.model import Version
from promptverse.promptdoc import PromptInfo

SEALED_NOW = "20251201T100000Z"
DOLLAR = chr(36)


def run_cli(cwd: Path, *args: str, interactive: bool = False) -> Result:
    """Run the CLI in a folder with an injected environment and a fixed clock."""
    return CliRunner().invoke(
        main, list(args), obj=make_environment(cwd, interactive=interactive)
    )


def setup(
    tmp_path: Path,
    versions: list[Version],
    *,
    active: str | None = None,
    info: PromptInfo | None = None,
) -> Path:
    """Create a project holding one prompt called bot and return the project root."""
    project = make_project(tmp_path)
    write_prompt(project / "prompts", "bot", versions, active=active, info=info)
    return project


def file_text(project: Path, name: str) -> str:
    """Read a file of the bot prompt."""
    return (project / "prompts" / "bot" / name).read_text()


def test_upgrade_seals_the_first_draft_and_activates_it(tmp_path: Path) -> None:
    """The root becomes active and sealed, and the summary says so."""
    project = setup(tmp_path, [make_version(FIRST, None, body="Hello\n")])

    result = run_cli(project, "upgrade", "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == f"upgrade: none -> {FIRST} (sealed)\n"
    assert file_text(project, "VERSION") == f"{FIRST}\n"
    assert f"sealed_at: {SEALED_NOW}\n" in file_text(project, f"{FIRST}.md")
    assert "sha256: " in file_text(project, f"{FIRST}.md")
