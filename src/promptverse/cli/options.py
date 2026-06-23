"""Command line options shared by several commands."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import click


def common_options[F: Callable[..., Any]](command: F) -> F:
    """Add the options every command accepts.

    These are ``--config PATH``, ``--no-input`` and ``--no-color``. They are written
    after the subcommand name, for example ``prompt init --no-input``.

    Args:
        command: The command function to decorate.

    Returns:
        The same function with the options attached.
    """
    options = [
        click.option(
            "--config",
            "config",
            type=click.Path(path_type=Path, dir_okay=False),
            default=None,
            help="Use this config file instead of searching for one.",
        ),
        click.option(
            "--no-input",
            "no_input",
            is_flag=True,
            help="Never prompt. A missing value is an error.",
        ),
        click.option(
            "--no-color",
            "no_color",
            is_flag=True,
            help="Do not color output. The NO_COLOR variable does the same.",
        ),
    ]
    for option in reversed(options):
        command = option(command)
    return command


def mutating_options[F: Callable[..., Any]](command: F) -> F:
    """Add the options of commands that change files: ``--dry-run`` and ``--quiet``.

    Args:
        command: The command function to decorate.

    Returns:
        The same function with the options attached.
    """
    options = [
        click.option(
            "--dry-run",
            "dry_run",
            is_flag=True,
            help="Print what would change and write nothing.",
        ),
        click.option(
            "--quiet",
            "-q",
            "quiet",
            is_flag=True,
            help="Do not print informational lines.",
        ),
    ]
    for option in reversed(options):
        command = option(command)
    return command


def confirm_options[F: Callable[..., Any]](command: F) -> F:
    """Add ``--yes`` to commands that ask for confirmation.

    Args:
        command: The command function to decorate.

    Returns:
        The same function with ``--yes`` and ``-y`` attached.
    """
    return click.option(
        "--yes",
        "-y",
        "yes",
        is_flag=True,
        help="Skip confirmation prompts.",
    )(command)


def json_option[F: Callable[..., Any]](command: F) -> F:
    """Add ``--json`` to commands that print information.

    Args:
        command: The command function to decorate.

    Returns:
        The same function with ``--json`` attached.
    """
    return click.option(
        "--json",
        "as_json",
        is_flag=True,
        help="Print machine-readable JSON and nothing else on stdout.",
    )(command)


def local_option[F: Callable[..., Any]](command: F) -> F:
    """Add ``--local`` to commands that print times.

    Args:
        command: The command function to decorate.

    Returns:
        The same function with ``--local`` attached.
    """
    return click.option(
        "--local",
        "local",
        is_flag=True,
        help="Show times in the local time zone instead of UTC.",
    )(command)


def read_options[F: Callable[..., Any]](command: F) -> F:
    """Add ``--json`` and ``--local`` to commands that print information and times.

    Args:
        command: The command function to decorate.

    Returns:
        The same function with both options attached.
    """
    return json_option(local_option(command))
