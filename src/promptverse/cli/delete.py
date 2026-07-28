"""The delete command: remove a version, with the side effects spelled out."""

from pathlib import Path

import click

from promptverse.apply import apply_plan
from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, confirm_options, mutating_options
from promptverse.cli.project import (
    confirm,
    dry_run_text,
    emit_warning,
    load_project,
    load_prompt,
    require_option,
)
from promptverse.deletion import plan_delete
from promptverse.graph import build_graph
from promptverse.plan import render_plan
from promptverse.resolve import resolve_target

UNDO_WARNING = "this cannot be undone, except through git"


@click.command(name="delete")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@click.option("--version", "version", metavar="TARGET", help="The version to delete.")
@click.option(
    "--cascade",
    is_flag=True,
    help="Also delete every version derived from it, instead of reparenting them.",
)
@common_options
@mutating_options
@confirm_options
@click.pass_obj
def delete_command(
    env: Environment,
    name: str | None,
    version: str | None,
    cascade: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
    yes: bool,
) -> None:
    """Delete one version file and keep VERSION, tags and the changelog consistent."""
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    token = require_option(env, version, "--version", "Version", no_input)
    target = resolve_target(build_graph(state.versions.values()), state.tags, token)
    change = plan_delete(state, target, cascade=cascade)
    for warning in change.warnings:
        emit_warning(warning)
    shown = render_plan(change.plan, project.root)
    if dry_run:
        click.echo(dry_run_text(change.summary, shown))
        return
    confirm(env, yes, no_input, [*shown.splitlines(), UNDO_WARNING])
    apply_plan(change.plan, project.prompts_dir)
    if quiet:
        return
    click.echo(change.summary)
    for note in change.plan.notes:
        click.echo(f"  {note}")
