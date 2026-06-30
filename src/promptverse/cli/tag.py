"""The tag command group: set, remove and list the named pointers to versions."""

from pathlib import Path

import click

from promptverse.cli.activate import emit_result
from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, json_option, mutating_options
from promptverse.cli.project import load_project, load_prompt
from promptverse.cli.reading import emit_json, open_prompt
from promptverse.render import render_tag_list, tag_list_to_json
from promptverse.tagging import plan_tag_rm, plan_tag_set, select_tag_target


@click.group(name="tag")
def tag_group() -> None:
    """Name versions, such as prod, so they can be used as targets."""


@tag_group.command(name="set")
@click.argument("tag")
@click.option(
    "--version", "version", metavar="TARGET", help="Default: the active version."
)
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@common_options
@mutating_options
@click.pass_obj
def set_command(
    env: Environment,
    tag: str,
    version: str | None,
    name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Point TAG at a version, creating the tag or moving it."""
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    result = plan_tag_set(state, tag, select_tag_target(state, version))
    emit_result(result, project, dry_run, quiet)


@tag_group.command(name="rm")
@click.argument("tag")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@common_options
@mutating_options
@click.pass_obj
def rm_command(
    env: Environment,
    tag: str,
    name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Remove TAG. Removing the last tag deletes the TAGS file."""
    project = load_project(env, config)
    state = load_prompt(env, project, name, no_input)
    state.ensure_loadable()
    emit_result(plan_tag_rm(state, tag), project, dry_run, quiet)


@tag_group.command(name="list")
@click.option("--name", metavar="NAME", help="The prompt to act on.")
@common_options
@json_option
@click.pass_obj
def list_command(
    env: Environment,
    name: str | None,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    as_json: bool,
) -> None:
    """List the tags, sorted, with the version each points at."""
    _, state = open_prompt(env, config, name, no_input)
    if as_json:
        emit_json(tag_list_to_json(state))
    else:
        click.echo(render_tag_list(state))
