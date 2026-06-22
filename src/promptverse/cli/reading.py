"""The commands that only read: list, current, heads, log and diff."""

import json
from datetime import tzinfo
from pathlib import Path

import click

from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, read_options
from promptverse.cli.project import emit_warning, load_project
from promptverse.render import list_to_json, render_list, summarize
from promptverse.store import PromptState, list_prompt_names, read_prompt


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


@click.command(name="list")
@common_options
@read_options
@click.pass_obj
def list_command(
    env: Environment,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    as_json: bool,
    local: bool,
) -> None:
    """List every prompt with its active version and counts."""
    project = load_project(env, config)
    states = [
        read_prompt(project.prompts_dir, name)
        for name in list_prompt_names(project.prompts_dir)
    ]
    for state in states:
        warn_load_problems(state)
    summaries = [summarize(state) for state in states]
    if as_json:
        emit_json(list_to_json(summaries))
    else:
        click.echo(render_list(summaries, zone_for(env, local)))
