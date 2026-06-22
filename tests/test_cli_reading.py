"""Tests for the commands that only read."""

import json
from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_project,
    make_version,
    run_cli,
    write_prompt,
)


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
