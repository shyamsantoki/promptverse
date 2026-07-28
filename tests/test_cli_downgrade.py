"""Tests for the downgrade command."""

from pathlib import Path

import pytest
from builders import (
    FIRST,
    SECOND,
    THIRD,
    bot_file,
    make_version,
    run_cli,
    setup_bot,
)

from promptverse.model import Version

FOURTH = "20251203T090000Z"


def line() -> list[Version]:
    """Build three sealed versions in a line: A, B, C."""
    return [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version(THIRD, SECOND, body="Three\n", sealed=True),
    ]


def test_downgrade_goes_to_the_parent_by_default(tmp_path: Path) -> None:
    """With no target, one step back."""
    project = setup_bot(tmp_path, line(), active=THIRD)

    result = run_cli(project, "downgrade", "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == f"downgrade: {THIRD} -> {SECOND}\n"
    assert bot_file(project, "VERSION") == f"{SECOND}\n"


@pytest.mark.parametrize(
    ("token", "expected"),
    [("-1", SECOND), ("-2", FIRST), ("base", FIRST), (FIRST, FIRST)],
)
def test_downgrade_accepts_minus_n_base_and_a_plain_target(
    tmp_path: Path, token: str, expected: str
) -> None:
    """A leading minus is read as a target and not as an unknown option."""
    project = setup_bot(tmp_path, line(), active=THIRD)

    result = run_cli(project, "downgrade", token, "--name", "bot")

    assert result.exit_code == 0, result.stderr
    assert result.stdout == f"downgrade: {THIRD} -> {expected}\n"


def test_downgrade_before_the_target_option_also_parses_the_negative_number(
    tmp_path: Path,
) -> None:
    """The order of the target and the options does not matter."""
    project = setup_bot(tmp_path, line(), active=THIRD)

    result = run_cli(project, "downgrade", "--name", "bot", "-1")

    assert (result.exit_code, result.stdout) == (0, f"downgrade: {THIRD} -> {SECOND}\n")


@pytest.mark.parametrize("token", [None, "-1", "-5", "base"])
def test_downgrade_at_the_root_is_an_error(tmp_path: Path, token: str | None) -> None:
    """E_AT_ROOT, however it was asked."""
    project = setup_bot(tmp_path, line(), active=FIRST)
    args = ["downgrade", "--name", "bot", *([token] if token else [])]

    result = run_cli(project, *args)

    assert result.exit_code == 1
    assert result.stderr == "error[E_AT_ROOT]: already at root\n"


def test_downgrade_past_the_root_with_minus_n_is_an_error(tmp_path: Path) -> None:
    """Asking for more steps than there are."""
    project = setup_bot(tmp_path, line(), active=SECOND)

    result = run_cli(project, "downgrade", "-2", "--name", "bot")

    assert "error[E_AT_ROOT]" in result.stderr


def test_downgrade_with_nothing_active_is_an_error(tmp_path: Path) -> None:
    """There is no version to go back from."""
    project = setup_bot(tmp_path, line())

    result = run_cli(project, "downgrade", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_NO_ACTIVE]" in result.stderr
    assert "-1" in result.stderr


def test_downgrade_to_a_newer_version_names_the_upgrade_command(tmp_path: Path) -> None:
    """E_WRONG_DIRECTION."""
    project = setup_bot(tmp_path, line(), active=FIRST)

    result = run_cli(project, "downgrade", THIRD, "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_WRONG_DIRECTION]" in result.stderr
    assert f"hint: use: prompt upgrade {THIRD}" in result.stderr


def test_downgrade_to_another_branch_names_the_fork_point(tmp_path: Path) -> None:
    """E_NOT_RELATED, with the common ancestor to go back to."""
    versions = [*line(), make_version(FOURTH, FIRST, body="Other\n", sealed=True)]
    project = setup_bot(tmp_path, versions, active=THIRD)

    result = run_cli(project, "downgrade", FOURTH, "--name", "bot")

    assert result.exit_code == 1
    assert f"error[E_NOT_RELATED]: {FOURTH} is on another branch" in result.stderr
    assert f"downgrade to {FIRST} [initial] a change" in result.stderr


def test_downgrade_onto_a_draft_ancestor_seals_it_first(tmp_path: Path) -> None:
    """An activated version is always sealed, even one that was never activated."""
    versions = [
        make_version(FIRST, None, body="One\n"),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
    ]
    project = setup_bot(tmp_path, versions, active=SECOND)

    result = run_cli(project, "downgrade", "--name", "bot")

    assert result.stdout == f"downgrade: {SECOND} -> {FIRST} (sealed)\n"
    assert "sha256: " in bot_file(project, f"{FIRST}.md")


def test_downgrade_resolves_a_tag_as_the_target(tmp_path: Path) -> None:
    """Tags work wherever a version is expected."""
    project = setup_bot(tmp_path, line(), active=THIRD, tags={"stable": FIRST})

    result = run_cli(project, "downgrade", "stable", "--name", "bot")

    assert result.stdout == f"downgrade: {THIRD} -> {FIRST}\n"


def test_downgrade_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path) -> None:
    """Only VERSION would change when the target is sealed."""
    project = setup_bot(tmp_path, line(), active=THIRD)

    result = run_cli(project, "downgrade", "--name", "bot", "--dry-run")

    assert result.stdout == (
        f"(dry run) downgrade: {THIRD} -> {SECOND}\n"
        "Planned changes:\n"
        "  change prompts/bot/VERSION\n"
    )
    assert bot_file(project, "VERSION") == f"{THIRD}\n"
