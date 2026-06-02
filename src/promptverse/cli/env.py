"""What a command may know about the process it runs in, passed in and not global."""

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Self

from promptverse.ids import Clock, clock_from_env

NO_INPUT_ENV = "PROMPTVERSE_NO_INPUT"
NO_COLOR_ENV = "NO_COLOR"


@dataclass(frozen=True)
class Environment:
    """The facts about the process that commands depend on.

    Attributes:
        cwd: The current directory.
        environ: The environment variables.
        clock: The source of the current time.
        stdin_is_tty: Whether standard input is a terminal.
        stdout_is_tty: Whether standard output is a terminal.
        stdout_encoding: The encoding of standard output, if known.
        zone: The local time zone, used by ``--local``.
    """

    cwd: Path
    environ: Mapping[str, str]
    clock: Clock
    stdin_is_tty: bool
    stdout_is_tty: bool
    stdout_encoding: str | None
    zone: tzinfo | None

    @classmethod
    def system(cls) -> Self:
        """Read the facts from the running process.

        Returns:
            An environment for the real current directory, variables and terminal.
            The clock is the system clock unless ``PROMPTVERSE_FAKE_NOW`` fixes it.
        """
        return cls(
            cwd=Path.cwd(),
            environ=dict(os.environ),
            clock=clock_from_env(os.environ),
            stdin_is_tty=sys.stdin.isatty(),
            stdout_is_tty=sys.stdout.isatty(),
            stdout_encoding=sys.stdout.encoding,
            zone=datetime.now().astimezone().tzinfo,
        )


def is_interactive(env: Environment, no_input: bool) -> bool:
    """Decide whether a command may ask the user questions.

    A command is non-interactive with ``--no-input``, with
    ``PROMPTVERSE_NO_INPUT=1``, or when standard input is not a terminal.

    Args:
        env: The process facts.
        no_input: Whether ``--no-input`` was given.

    Returns:
        True if prompting is allowed.
    """
    return not (
        no_input or env.environ.get(NO_INPUT_ENV) == "1" or not env.stdin_is_tty
    )


def use_color(env: Environment, no_color: bool) -> bool:
    """Decide whether output may be colored.

    Color is used on a terminal, and turned off by ``--no-color`` or by the
    ``NO_COLOR`` variable when it is set to anything but an empty string.

    Args:
        env: The process facts.
        no_color: Whether ``--no-color`` was given.

    Returns:
        True if ANSI color codes may be written.
    """
    return env.stdout_is_tty and not no_color and not env.environ.get(NO_COLOR_ENV)
