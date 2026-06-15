"""The upgrade and downgrade commands: move the VERSION pointer."""

from pathlib import Path

import click

from promptverse.activation import Command, plan_activation
from promptverse.apply import apply_plan
from promptverse.cli.env import Environment
from promptverse.cli.project import load_project, load_prompt
from promptverse.graph import build_graph
from promptverse.moves import resolve_move
from promptverse.plan import render_plan

# Targets such as -1 look like options, so unknown options are read as arguments.
CONTEXT = {"ignore_unknown_options": True}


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
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    graph = build_graph(state.versions.values())
    move = resolve_move(graph, state.tags, state.active, target, command)
    result = plan_activation(state, move, command, env.clock.now(), force=force)
    for warning in result.warnings:
        click.echo(f"warning: {warning}", err=True)
    if not result.changed:
        click.echo(result.summary)
        return
    if dry_run:
        click.echo(result.summary)
        click.echo(render_plan(result.plan, project.root))
        return
    apply_plan(result.plan, project.prompts_dir)
    if not quiet:
        click.echo(result.summary)
