"""The init command: create prompts.toml and the prompts directory."""

from pathlib import Path

import click

from promptverse.cli.env import Environment, is_interactive
from promptverse.config import find_config
from promptverse.errors import ErrorCode, PromptverseError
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
