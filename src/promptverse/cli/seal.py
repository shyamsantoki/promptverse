"""The seal command: lock a version with its hash without activating it."""

from pathlib import Path

import click

from promptverse.activation import plan_seal
from promptverse.cli.activate import emit_result
from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, mutating_options
from promptverse.cli.project import load_project, load_prompt, require_option
from promptverse.graph import build_graph
from promptverse.resolve import resolve_target


@click.command(name="seal")
@click.option("--version", "version", metavar="TARGET", help="The version to seal.")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@click.option(
    "--force",
    is_flag=True,
    help="Seal an unedited copy, or repair a seal that no longer matches.",
)
@common_options
@mutating_options
@click.pass_obj
def seal_command(
    env: Environment,
    version: str | None,
    name: str | None,
    force: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Lock a version with its hash and the time, without changing VERSION."""
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    token = require_option(env, version, "--version", "Version", no_input)
    graph = build_graph(state.versions.values())
    target = resolve_target(graph, state.tags, token)
    result = plan_seal(state, target, env.clock.now(), force=force)
    emit_result(result, project, dry_run, quiet)
