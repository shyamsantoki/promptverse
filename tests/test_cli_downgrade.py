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
