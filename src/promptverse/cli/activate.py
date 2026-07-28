"""The upgrade and downgrade commands: move the VERSION pointer."""

import difflib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import click

from promptverse.activation import Command, plan_activation
from promptverse.apply import apply_plan
from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, mutating_options
from promptverse.cli.project import (
    dry_run_text,
    emit_warning,
    load_project,
    load_prompt,
)
from promptverse.config import Config
from promptverse.graph import build_graph
from promptverse.moves import resolve_move
from promptverse.plan import Change, render_plan
from promptverse.resolve import STEP_PATTERN

# Targets such as -1 look like options, so unknown options are read as arguments.
CONTEXT = {"ignore_unknown_options": True}


def reject_mistyped_option(target: str | None) -> None:
    """Report a dashed argument that is not a step as the unknown option it is.

    Targets such as ``-1`` start with a dash, so click lets every unknown option
    through as the target. No tag or ID starts with a dash, so anything else that
    does is a mistyped flag.

    Args:
        target: The TARGET argument, or None.

    Raises:
        click.NoSuchOption: If the target starts with a dash and is not ``-N``.
            Click's usual message and its closest match are given.
    """
    if target is None or not target.startswith("-") or STEP_PATTERN.fullmatch(target):
        return
    context = click.get_current_context()
    known = [
        flag
        for param in context.command.params
        if isinstance(param, click.Option)
        for flag in param.opts
    ]
    close = difflib.get_close_matches(target, known, n=1)
    raise click.NoSuchOption(target, possibilities=close, ctx=context)


def emit_result(result: Change, project: Config, dry_run: bool, quiet: bool) -> None:
    """Print the outcome of a planned change and apply it unless it is a dry run.

    Warnings go to stderr first. A change that does nothing just prints its summary.
    A dry run prints the summary and the plan. Otherwise the plan is applied and the
    summary is printed unless ``quiet`` is set.

    Args:
        result: The planned change.
        project: The loaded project.
        dry_run: Whether to write nothing.
        quiet: Whether to hide the summary line after a real change.
    """
    for warning in result.warnings:
        emit_warning(warning)
    if not result.changed:
        click.echo(result.summary)
        return
    if dry_run:
        click.echo(dry_run_text(result.summary, render_plan(result.plan, project.root)))
        return
    apply_plan(result.plan, project.prompts_dir)
    if not quiet:
        click.echo(result.summary)


def run_activation(
    env: Environment,
    command: Command,
    target: str | None,
    name: str | None,
    force: bool,
    config: Path | None,
    no_input: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Resolve a target, plan the move and apply it, or print the plan.

    Args:
        env: The process facts.
        command: Whether this is an upgrade or a downgrade.
        target: The TARGET argument, or None for the command's default.
        name: The ``--name`` value.
        force: Whether an unedited copy of the parent may be activated.
        config: The ``--config`` value.
        no_input: Whether ``--no-input`` was given.
        dry_run: Whether to print the plan and write nothing.
        quiet: Whether to hide the informational line.
    """
    reject_mistyped_option(target)
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    graph = build_graph(state.versions.values())
    move = resolve_move(graph, state.tags, state.active, target, command)
    result = plan_activation(state, move, command, env.clock.now(), force=force)
    emit_result(result, project, dry_run, quiet)


def activation_options[F: Callable[..., Any]](command: F) -> F:
    """Add the argument and options that upgrade and downgrade share.

    Args:
        command: The command function to decorate.

    Returns:
        The same function with the target, ``--name`` and ``--force`` attached,
        followed by the common and mutating options.
    """
    decorators = [
        click.argument("target", required=False),
        click.option("--name", metavar="NAME", help="The prompt to act on."),
        click.option(
            "--force", is_flag=True, help="Activate an unedited copy of the parent."
        ),
        common_options,
        mutating_options,
    ]
    for decorator in reversed(decorators):
        command = decorator(command)
    return command


@click.command(name="upgrade", context_settings=CONTEXT)
@activation_options
@click.pass_obj
def upgrade_command(
    env: Environment,
    target: str | None,
    name: str | None,
    force: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Activate a newer version: head (the default), +N, an ID or a tag."""
    run_activation(
        env, Command.UPGRADE, target, name, force, config, no_input, dry_run, quiet
    )


@click.command(name="downgrade", context_settings=CONTEXT)
@activation_options
@click.pass_obj
def downgrade_command(
    env: Environment,
    target: str | None,
    name: str | None,
    force: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Activate an older version: -1 (the default), -N, base, an ID or a tag."""
    run_activation(
        env, Command.DOWNGRADE, target, name, force, config, no_input, dry_run, quiet
    )
