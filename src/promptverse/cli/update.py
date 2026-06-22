"""The update command: start a new draft version from an existing one."""

from pathlib import Path

import click

from promptverse.apply import apply_plan
from promptverse.authoring import plan_update, select_parent, validate_type
from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, confirm_options, mutating_options
from promptverse.cli.project import confirm, load_project, load_prompt, require_option
from promptverse.graph import build_graph, describe_version
from promptverse.plan import render_plan, show_path
from promptverse.store import VERSION_SUFFIX


@click.command(name="update")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@click.option("-m", "--message", help="One line saying what changes.")
@click.option("--type", "version_type", metavar="TYPE", help="The kind of change.")
@click.option("--version", "parent", metavar="PARENT", help="Derive from this version.")
@common_options
@mutating_options
@confirm_options
@click.pass_obj
def update_command(
    env: Environment,
    name: str | None,
    message: str | None,
    version_type: str | None,
    parent: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
    yes: bool,
) -> None:
    """Create a draft version derived from the active one, or from --version."""
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    text = require_option(env, message, "--message", "Message", no_input)
    chosen_type = validate_type(version_type or project.default_type, project.types)
    new = plan_update(
        state, select_parent(state, parent), text, chosen_type, env.clock.now()
    )
    for warning in new.warnings:
        click.echo(warning, err=True)
    if dry_run:
        click.echo(render_plan(new.plan, project.root))
        return
    if new.drafts:
        graph = build_graph(state.versions.values())
        listing = [f"  {describe_version(graph, draft)}" for draft in new.drafts]
        confirm(
            env,
            yes,
            no_input,
            ["drafts already exist, a new one starts another line of work:", *listing],
        )
    apply_plan(new.plan, project.prompts_dir)
    if quiet:
        return
    path = show_path(state.path / f"{new.version_id}{VERSION_SUFFIX}", project.root)
    click.echo(f"Created draft {new.version_id} from {new.parent_id}")
    click.echo(f"  {path}")
    click.echo(f"Edit it, then run: prompt upgrade --name {state.name}")
