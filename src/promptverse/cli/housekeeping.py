"""The rename and sync commands."""

from pathlib import Path

import click

from promptverse.cli.activate import emit_result
from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, mutating_options
from promptverse.cli.project import load_project, load_prompt, require_option
from promptverse.housekeeping import plan_rename, plan_sync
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
