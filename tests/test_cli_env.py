"""Tests for the process environment that commands receive."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from builders import make_environment

from promptverse.cli.env import Environment, is_interactive, use_color
from promptverse.ids import SystemClock


def test_system_environment_reflects_the_running_process() -> None:
    """The real environment has the real directory and clock."""
    env = Environment.system()

    assert env.cwd == Path.cwd()
    assert isinstance(env.clock, SystemClock)
    assert isinstance(env.stdin_is_tty, bool)


@pytest.mark.parametrize(
    ("tty", "no_input", "variable", "expected"),
    [
        (True, False, None, True),
        (False, False, None, False),
        (True, True, None, False),
        (True, False, "1", False),
        (True, False, "0", True),
        (True, False, "", True),
    ],
)
def test_is_interactive_needs_a_terminal_and_no_opt_out(
    tmp_path: Path, tty: bool, no_input: bool, variable: str | None, expected: bool
) -> None:
    """--no-input, PROMPTVERSE_NO_INPUT=1 or a piped stdin all turn prompting off."""
    environ = {} if variable is None else {"PROMPTVERSE_NO_INPUT": variable}
    env = make_environment(tmp_path, environ, interactive=tty)

    assert is_interactive(env, no_input) is expected


@pytest.mark.parametrize(
    ("terminal", "flag", "variable", "expected"),
    [
        (True, False, None, True),
        (False, False, None, False),
        (True, True, None, False),
        (True, False, "1", False),
        (True, False, "", True),
    ],
)
def test_use_color_needs_a_terminal_and_no_opt_out(
    tmp_path: Path, terminal: bool, flag: bool, variable: str | None, expected: bool
) -> None:
    """--no-color and a non-empty NO_COLOR turn color off, and so does a pipe."""
    environ = {} if variable is None else {"NO_COLOR": variable}
    env = make_environment(tmp_path, environ, color_terminal=terminal)

    assert use_color(env, flag) is expected


def test_system_environment_uses_a_fixed_clock_when_the_test_hook_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PROMPTVERSE_FAKE_NOW fixes the time for every command."""
    monkeypatch.setenv("PROMPTVERSE_FAKE_NOW", "20251130T190234Z")

    assert Environment.system().clock.now() == datetime(
        2025, 11, 30, 19, 2, 34, tzinfo=UTC
    )
