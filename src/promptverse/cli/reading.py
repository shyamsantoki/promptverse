"""The commands that only read: list, current, heads, log and diff."""

import json
from datetime import tzinfo
from pathlib import Path

import click

from promptverse.cli.env import Environment, use_color
from promptverse.cli.options import common_options, json_option, read_options
from promptverse.cli.project import emit_warning, load_project, load_prompt
from promptverse.config import Config
from promptverse.graph import build_graph
from promptverse.moves import resolve_diff_pair
from promptverse.render import (
    choose_glyphs,
    heads_to_json,
    list_to_json,
    log_to_json,
    render_diff,
    render_graph,
    render_heads,
    render_list,
    render_tree,
    summarize,
    versions_differ,
)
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


def open_prompt(
    env: Environment, config: Path | None, name: str | None, no_input: bool
) -> tuple[Config, PromptState]:
    """Load the project and one prompt for a read command.

    Unreadable files are reported as warnings and do not stop the command.

    Args:
        env: The process facts.
        config: The ``--config`` value.
        name: The ``--name`` value.
        no_input: Whether ``--no-input`` was given.

    Returns:
        The project and the prompt as read.
    """
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    warn_load_problems(state)
    return project, state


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


@click.command(name="current")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@common_options
@json_option
@click.pass_obj
def current_command(
    env: Environment,
    name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    as_json: bool,
) -> None:
    """Print the active version ID, or exit 1 when nothing is active."""
    _, state = open_prompt(env, config, name, no_input)
    if state.active is None:
        click.echo("no active version", err=True)
        click.get_current_context().exit(1)
    if as_json:
        emit_json({"name": state.name, "version": state.active})
    else:
        click.echo(state.active)


@click.command(name="heads")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@common_options
@json_option
@click.pass_obj
def heads_command(
    env: Environment,
    name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    as_json: bool,
) -> None:
    """List the tips of every branch, with their status."""
    _, state = open_prompt(env, config, name, no_input)
    if as_json:
        emit_json(heads_to_json(state))
    else:
        click.echo(render_heads(state))


@click.command(name="log")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@click.option(
    "--long", "long", is_flag=True, help="Add each version's state, time and file path."
)
@click.option(
    "--tree",
    is_flag=True,
    help="Draw the tree from the root instead of the graph.",
)
@click.option(
    "--ascii",
    "ascii_only",
    is_flag=True,
    help="With --tree, draw with ASCII characters.",
)
@common_options
@read_options
@click.pass_obj
def log_command(
    env: Environment,
    name: str | None,
    long: bool,
    tree: bool,
    ascii_only: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    as_json: bool,
    local: bool,
) -> None:
    """Draw the versions of a prompt as a graph, newest first."""
    project, state = open_prompt(env, config, name, no_input)
    if as_json:
        emit_json(log_to_json(state))
        return
    zone = zone_for(env, local)
    if tree:
        glyphs = choose_glyphs(ascii_only, env.stdout_encoding)
        click.echo(render_tree(state, zone, glyphs, long=long, base=project.root))
    else:
        click.echo(render_graph(state, zone, long=long, base=project.root))


@click.command(name="diff")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@click.option(
    "--from",
    "from_token",
    metavar="A",
    help="The older version. Default: the parent of --to.",
)
@click.option(
    "--to", "to_token", metavar="B", help="The newer version. Default: the active one."
)
@click.option(
    "--exit-code", is_flag=True, help="Exit 1 when there are differences, 0 when none."
)
@common_options
@click.pass_obj
def diff_command(
    env: Environment,
    name: str | None,
    from_token: str | None,
    to_token: str | None,
    exit_code: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
) -> None:
    """Show how the body and config of two versions differ."""
    _, state = open_prompt(env, config, name, no_input)
    graph = build_graph(state.versions.values())
    old_id, new_id = resolve_diff_pair(
        graph, state.tags, state.active, from_token, to_token
    )
    old, new = state.versions[old_id], state.versions[new_id]
    click.echo(render_diff(old, new, color=use_color(env, no_color)))
    if exit_code and versions_differ(old, new):
        click.get_current_context().exit(1)
