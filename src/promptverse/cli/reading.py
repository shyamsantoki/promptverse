"""The commands that only read: list, current, heads, log and diff."""

import json
from datetime import tzinfo

import click

from promptverse.cli.env import Environment
from promptverse.cli.project import emit_warning
from promptverse.store import PromptState


def emit_json(document: object) -> None:
    """Print a JSON document to stdout, and nothing else.

    Args:
        document: Any JSON compatible value.
    """
    click.echo(json.dumps(document, indent=2, ensure_ascii=False))


def zone_for(env: Environment, local: bool) -> tzinfo | None:
    """Pick the time zone to show times in.

    Args:
        env: The process facts.
        local: Whether ``--local`` was given.

    Returns:
        The local zone for ``--local``, otherwise None, which means UTC.
    """
    return env.zone if local else None


def warn_load_problems(state: PromptState) -> None:
    """Tell the user about files that could not be read, without stopping.

    Read commands show what they can, and ``validate`` gives the full report.

    Args:
        state: The prompt as read from disk.
    """
    for problem in state.errors:
        reason = problem.error.message.removeprefix(f"{problem.file}: ")
        emit_warning(f"could not read {state.name}/{problem.file}: {reason}")
