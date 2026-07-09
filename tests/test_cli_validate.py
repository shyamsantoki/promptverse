"""Tests for the validate command."""

from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_version,
    run_cli,
    setup_bot,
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
