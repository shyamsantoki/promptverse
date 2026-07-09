"""The validate command: check every prompt and report what is wrong."""

from pathlib import Path

import click

from promptverse.cli.env import Environment
from promptverse.cli.options import common_options, json_option
from promptverse.cli.project import load_project
from promptverse.cli.reading import emit_json
from promptverse.store import list_prompt_names, read_prompt, require_prompt_dir
from promptverse.validate import (
    format_problem,
    has_failures,
    report_to_json,
    validate_project,
)

CLEAN_TEXT = "No problems found."


@click.command(name="validate")
@click.option(
    "--name", metavar="NAME", help="Check only this prompt. Default: all of them."
)
@click.option("--strict", is_flag=True, help="Treat warnings as failures.")
@common_options
@json_option
@click.pass_obj
def validate_command(
    env: Environment,
    name: str | None,
    strict: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    as_json: bool,
) -> None:
    """Check the config and prompts. Exits 1 on an error, or a warning with --strict."""
    project = load_project(env, config)
    if name is not None:
        require_prompt_dir(project.prompts_dir, name)
    names = [name] if name is not None else list_prompt_names(project.prompts_dir)
    states = [read_prompt(project.prompts_dir, prompt) for prompt in names]
    problems = validate_project(project, states)
    if as_json:
        emit_json(report_to_json(problems, strict))
    elif problems:
        for problem in problems:
            click.echo(format_problem(problem))
    else:
        click.echo(CLEAN_TEXT)
    if has_failures(problems, strict):
        click.get_current_context().exit(1)
