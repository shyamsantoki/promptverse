"""Tests for the commands that only read."""

import json
from dataclasses import replace
from datetime import timedelta, timezone
from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_environment,
    make_project,
    make_version,
    run_cli,
    setup_bot,
    write_prompt,
)
from click.testing import CliRunner

from promptverse.cli import main


def two_prompts(tmp_path: Path) -> Path:
    """Create a project with prompts zeta (all sealed, active) and alpha (one draft)."""
    project = make_project(tmp_path)
    write_prompt(
        project / "prompts",
        "zeta",
        [
            make_version(FIRST, None, sealed=True),
            make_version(SECOND, FIRST, sealed=True),
        ],
        active=SECOND,
    )
    write_prompt(
        project / "prompts", "alpha", [make_version(FIRST, None, body="Draft\n")]
    )
    return project


def test_list_shows_a_table_sorted_by_name(tmp_path: Path) -> None:
    """Counts, the active version and the newest ID per prompt."""
    project = two_prompts(tmp_path)

    result = run_cli(project, "list")

    assert (result.exit_code, result.stderr) == (0, "")
    lines = result.stdout.splitlines()
    assert lines[0].split() == [
        "NAME",
        "ACTIVE",
        "VERSIONS",
        "DRAFTS",
        "HEADS",
        "UPDATED",
    ]
    assert lines[1].split()[:5] == ["alpha", "none", "1", "1", "1"]
    assert lines[2].split()[:5] == ["zeta", SECOND, "2", "0", "1"]
    assert lines[2].endswith("2025-12-01 10:15 UTC")


def test_list_says_how_to_add_a_prompt_when_there_are_none(tmp_path: Path) -> None:
    """An empty project gets a hint and exit 0."""
    result = run_cli(make_project(tmp_path), "list")

    assert (result.exit_code, result.stdout) == (
        0,
        "No prompts yet. Run: prompt add --name NAME\n",
    )


def test_list_json_is_an_array_with_only_json_on_stdout(tmp_path: Path) -> None:
    """The ID is raw, not a formatted time."""
    result = run_cli(two_prompts(tmp_path), "list", "--json")

    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {
            "name": "alpha",
            "active": None,
            "versions": 1,
            "drafts": 1,
            "heads": 1,
            "updated": FIRST,
        },
        {
            "name": "zeta",
            "active": SECOND,
            "versions": 2,
            "drafts": 0,
            "heads": 1,
            "updated": SECOND,
        },
    ]


def test_list_json_is_an_empty_array_for_an_empty_project(tmp_path: Path) -> None:
    """No prompts is still valid JSON."""
    result = run_cli(make_project(tmp_path), "list", "--json")

    assert json.loads(result.stdout) == []


def test_list_shows_times_in_the_local_zone(tmp_path: Path) -> None:
    """--local applies the environment's zone to the UPDATED column."""
    project = two_prompts(tmp_path)
    env = replace(make_environment(project), zone=timezone(timedelta(hours=2)))

    result = CliRunner().invoke(main, ["list", "--local"], obj=env)

    assert result.stdout.splitlines()[2].endswith("2025-12-01 12:15 +02:00")


def test_list_warns_about_an_unreadable_file_but_still_lists(tmp_path: Path) -> None:
    """A damaged prompt is still listed, and stderr names the skipped file."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hi\n", sealed=True)])
    (project / "prompts" / "bot" / f"{SECOND}.md").write_text("no front matter")

    result = run_cli(project, "list")

    assert result.exit_code == 0
    assert result.stderr.startswith(f"warning: could not read bot/{SECOND}.md: ")
    assert result.stdout.splitlines()[1].split()[:5] == ["bot", "none", "1", "0", "1"]


def test_list_without_a_project_suggests_init(tmp_path: Path) -> None:
    """E_NO_CONFIG."""
    result = run_cli(tmp_path, "list")

    assert result.exit_code == 1
    assert "error[E_NO_CONFIG]" in result.stderr
