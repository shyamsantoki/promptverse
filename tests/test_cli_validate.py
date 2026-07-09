"""Tests for the validate command."""

import json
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

from promptverse.model import Version


def sealed_chain() -> list[Version]:
    """Build a sealed root and a sealed child."""
    return [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
    ]


def test_validate_says_so_when_everything_is_fine(tmp_path: Path) -> None:
    """A well-kept prompt passes and the exit status is 0."""
    project = setup_bot(tmp_path, sealed_chain(), active=SECOND)

    result = run_cli(project, "validate")

    assert (result.exit_code, result.stdout, result.stderr) == (
        0,
        "No problems found.\n",
        "",
    )


def test_validate_prints_one_line_per_problem_with_its_code_and_path(
    tmp_path: Path,
) -> None:
    """The warning line has the form from the spec, and the exit status stays 0."""
    project = setup_bot(tmp_path, sealed_chain())

    result = run_cli(project, "validate")

    assert result.exit_code == 0
    assert result.stdout == (
        "warning[W_NO_ACTIVE] bot/VERSION: no version is active, run: prompt upgrade\n"
    )


def test_validate_fails_on_an_error_and_names_the_file(tmp_path: Path) -> None:
    """Acceptance criterion 10: an edited seal is E_SEAL_MISMATCH and exit 1."""
    project = setup_bot(tmp_path, sealed_chain(), active=SECOND)
    path = project / "prompts" / "bot" / f"{FIRST}.md"
    path.write_text(path.read_text().replace("One", "Hacked"))

    result = run_cli(project, "validate")

    assert result.exit_code == 1
    assert result.stdout.startswith(f"error[E_SEAL_MISMATCH] bot/{FIRST}.md: ")


def test_validate_strict_turns_warnings_into_a_failure(tmp_path: Path) -> None:
    """The same warning passes without --strict and fails with it."""
    project = setup_bot(tmp_path, sealed_chain())

    plain = run_cli(project, "validate")
    strict = run_cli(project, "validate", "--strict")

    assert (plain.exit_code, strict.exit_code) == (0, 1)
    assert plain.stdout == strict.stdout


def test_validate_json_has_ok_and_the_problem_list(tmp_path: Path) -> None:
    """The shape from the spec, with only JSON on stdout."""
    project = setup_bot(tmp_path, sealed_chain())

    result = run_cli(project, "validate", "--json")

    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "ok": True,
        "problems": [
            {
                "prompt": "bot",
                "code": "W_NO_ACTIVE",
                "severity": "warning",
                "path": "bot/VERSION",
                "message": "no version is active, run: prompt upgrade",
            }
        ],
    }


def test_validate_json_reports_not_ok_for_strict_and_for_errors(tmp_path: Path) -> None:
    """The ok field follows the exit status, and that follows --strict."""
    project = setup_bot(tmp_path, sealed_chain())

    strict = run_cli(project, "validate", "--json", "--strict")

    assert strict.exit_code == 1
    assert json.loads(strict.stdout)["ok"] is False


def test_validate_json_for_a_clean_project_is_ok_with_no_problems(
    tmp_path: Path,
) -> None:
    """An empty problem list."""
    project = setup_bot(tmp_path, sealed_chain(), active=SECOND)

    result = run_cli(project, "validate", "--json")

    assert json.loads(result.stdout) == {"ok": True, "problems": []}


def test_validate_checks_every_prompt_when_no_name_is_given(tmp_path: Path) -> None:
    """Problems from several prompts come out in prompt order."""
    project = make_project(tmp_path)
    write_prompt(project / "prompts", "zeta", sealed_chain())
    write_prompt(project / "prompts", "alpha", sealed_chain())

    result = run_cli(project, "validate")

    assert [line.split()[1] for line in result.stdout.splitlines()] == [
        "alpha/VERSION:",
        "zeta/VERSION:",
    ]


def test_validate_with_a_name_checks_only_that_prompt(tmp_path: Path) -> None:
    """The others are left out of the report."""
    project = make_project(tmp_path)
    write_prompt(project / "prompts", "alpha", sealed_chain())
    write_prompt(project / "prompts", "zeta", sealed_chain())

    result = run_cli(project, "validate", "--name", "zeta")

    assert "alpha" not in result.stdout
    assert "zeta/VERSION" in result.stdout


def test_validate_reports_a_prompt_name_that_does_not_exist(tmp_path: Path) -> None:
    """E_PROMPT_NOT_FOUND, as for the other commands."""
    result = run_cli(setup_bot(tmp_path, sealed_chain()), "validate", "--name", "nope")

    assert result.exit_code == 1
    assert "error[E_PROMPT_NOT_FOUND]: no prompt named 'nope'" in result.stderr


def test_validate_on_a_project_with_no_prompts_passes(tmp_path: Path) -> None:
    """Nothing to check is not a problem."""
    result = run_cli(make_project(tmp_path), "validate")

    assert (result.exit_code, result.stdout) == (0, "No problems found.\n")
