"""The rename and sync commands."""

from pathlib import Path

import click

from promptverse.apply import apply_plan
from promptverse.cli.activate import emit_result
from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, confirm_options, mutating_options
from promptverse.cli.project import (
    confirm_by_name,
    dry_run_text,
    load_project,
    load_prompt,
    require_name,
    require_option,
)
from promptverse.housekeeping import plan_destroy, plan_rename, plan_sync
from promptverse.plan import render_plan
from promptverse.store import prompt_path


@click.command(name="rename")
@click.option("--name", metavar="OLD", help="The prompt to rename.")
@click.option("--to", "new_name", metavar="NEW", help="The new name.")
@common_options
@mutating_options
@click.pass_obj
def rename_command(
    env: Environment,
    name: str | None,
    new_name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Rename a prompt's directory. Nothing inside it changes."""
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    target = require_option(env, new_name, "--to", "New name", no_input)
    exists = prompt_path(project.prompts_dir, target).exists()
    result = plan_rename(project.prompts_dir, state.name, target, new_exists=exists)
    emit_result(result, project, dry_run, quiet)


@click.command(name="sync")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@common_options
@mutating_options
@click.pass_obj
def sync_command(
    env: Environment,
    name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Regenerate the changelog in PROMPT.md from the version files."""
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    emit_result(plan_sync(state), project, dry_run, quiet)


GIT_REMINDER = "git history still contains the files"


@click.command(name="destroy")
@click.option("--name", metavar="NAME", help="The prompt to remove. Always required.")
@common_options
@mutating_options
@confirm_options
@click.pass_obj
def destroy_command(
    env: Environment,
    name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
    yes: bool,
) -> None:
    """Remove a whole prompt directory. --name is required, even for one prompt."""
    project = load_project(env, config)
    chosen = require_name(project, name)
    change = plan_destroy(project.prompts_dir, chosen)
    shown = render_plan(change.plan, project.root)
    if dry_run:
        click.echo(dry_run_text(change.summary, shown))
        return
    confirm_by_name(env, yes, no_input, chosen, shown.splitlines())
    apply_plan(change.plan, project.prompts_dir)
    if not quiet:
        click.echo(change.summary)
        click.echo(f"note: {GIT_REMINDER}")
