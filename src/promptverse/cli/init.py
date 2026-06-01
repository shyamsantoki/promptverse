"""The init command: create prompts.toml and the prompts directory."""

from pathlib import Path

import click

from promptverse.apply import apply_plan
from promptverse.authoring import INIT_LABEL, plan_init
from promptverse.cli.env import Environment, is_interactive
from promptverse.cli.options import common_options, mutating_options
from promptverse.config import CONFIG_FILE, find_config, resolve_dir
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.plan import render_plan, show_path
from promptverse.store import BACKUP_PREFIX, TEMP_PREFIX

DEFAULT_DIR = "prompts"
IGNORE_LINES = (f"{TEMP_PREFIX}*", f"{BACKUP_PREFIX}*")


def _parent_config(root: Path) -> Path | None:
    """Find a project config in a folder above the root, if there is one.

    Args:
        root: The folder init runs in.

    Returns:
        The path of the config found above, or None.

    Raises:
        PromptverseError: If the search itself fails, for example on a broken
            ``pyproject.toml``.
    """
    if root.parent == root:
        return None
    try:
        return find_config(root.parent, None, {})
    except PromptverseError as err:
        if err.code is ErrorCode.NO_CONFIG:
            return None
        raise


def _choose_dir(env: Environment, directory: str | None, no_input: bool) -> str:
    """Pick the prompts directory: the option, a prompt, or the default.

    Args:
        env: The process facts.
        directory: The ``--dir`` value, or None if it was omitted.
        no_input: Whether ``--no-input`` was given.

    Returns:
        The directory text to use.
    """
    if directory is not None:
        return directory
    if is_interactive(env, no_input):
        return str(click.prompt("Prompts directory", default=DEFAULT_DIR))
    return DEFAULT_DIR


@click.command(name="init")
@click.option(
    "--dir", "directory", metavar="PATH", help="Prompts directory, relative to here."
)
@click.option("--force", is_flag=True, help="Overwrite an existing prompts.toml.")
@common_options
@mutating_options
@click.pass_obj
def init_command(
    env: Environment,
    directory: str | None,
    force: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Create prompts.toml and the prompts directory in the current folder."""
    root = env.cwd
    chosen = _choose_dir(env, directory, no_input)
    prompts_dir = resolve_dir(chosen, root, INIT_LABEL)
    config_exists = (root / CONFIG_FILE).exists()
    dir_exists = prompts_dir.is_dir()
    plan = plan_init(
        root, chosen, config_exists=config_exists, dir_exists=dir_exists, force=force
    )
    if dry_run:
        click.echo(render_plan(plan, root))
        return
    nested = _parent_config(root)
    apply_plan(plan, root)
    if quiet:
        return
    if nested is not None:
        click.echo(
            f"note: {nested} exists above, so this creates a nested project", err=True
        )
    click.echo(f"{'Overwrote' if config_exists else 'Created'} {CONFIG_FILE}")
    if not dir_exists:
        click.echo(f"Created directory {show_path(prompts_dir, root)}")
    click.echo("Add these lines to .gitignore:")
    for line in IGNORE_LINES:
        click.echo(f"  {line}")
