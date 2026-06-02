"""Finding and loading the project that a command works on."""

from pathlib import Path

from promptverse.cli.env import Environment
from promptverse.config import Config, find_config, load_config


def load_project(env: Environment, config: Path | None) -> Config:
    """Find the config file and load it.

    The order is the ``--config`` path, then ``PROMPTVERSE_CONFIG``, then a walk up
    from the current directory.

    Args:
        env: The process facts.
        config: The ``--config`` value, or None if it was not given.

    Returns:
        The validated project settings.

    Raises:
        PromptverseError: If no config is found or it is not valid.
    """
    return load_config(find_config(env.cwd, config, env.environ))
