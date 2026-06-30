"""Tests for the rename and sync commands."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_version,
    run_cli,
    setup_bot,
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
