"""Finding and loading the project that a command works on."""

from pathlib import Path

import click

from promptverse.cli.env import Environment, is_interactive
from promptverse.config import Config, config_label, find_config, load_config
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.store import PromptState, list_prompt_names, read_prompt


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
        PromptverseError: If no config is found or it is not valid, or if ``dir``
            names a file. A folder that does not exist yet is fine.
    """
    project = load_config(find_config(env.cwd, config, env.environ))
    if project.prompts_dir.exists() and not project.prompts_dir.is_dir():
        raise PromptverseError(
            ErrorCode.FIELD,
            f"{config_label(project.path)}: key 'dir' names a file, not a folder",
            ["point dir at a folder inside the project"],
        )
    return project


def name_required(project: Config) -> PromptverseError:
    """Build the error for a command that cannot tell which prompt to act on.

    Args:
        project: The loaded project.

    Returns:
        An ``E_NAME_REQUIRED`` error that lists the prompts there are.
    """
    names = list_prompt_names(project.prompts_dir)
    hint = (
        f"prompts: {', '.join(names)}" if names else "no prompts yet, run: prompt add"
    )
    return PromptverseError(
        ErrorCode.NAME_REQUIRED,
        "missing required option --name",
        ["pass --name NAME", hint],
    )


def require_name(project: Config, name: str | None) -> str:
    """Return the ``--name`` of a command that never guesses the prompt.

    Args:
        project: The loaded project.
        name: The ``--name`` value, or None.

    Returns:
        The name.

    Raises:
        PromptverseError: With ``E_NAME_REQUIRED`` when it is missing, even if only
            one prompt exists.
    """
    if name is None:
        raise name_required(project)
    return name


def choose_prompt(
    env: Environment, project: Config, name: str | None, no_input: bool
) -> str:
    """Pick the prompt a command works on.

    ``--name`` wins. Without it, a terminal and exactly one prompt means that
    prompt is used, with a note on stderr so stdout stays clean for scripts.
    Anything else is an error that lists the prompts.

    Args:
        env: The process facts.
        project: The loaded project.
        name: The ``--name`` value, or None.
        no_input: Whether ``--no-input`` was given.

    Returns:
        The prompt name. It is not checked to exist here.

    Raises:
        PromptverseError: With ``E_NAME_REQUIRED`` when no name can be chosen.
    """
    if name is not None:
        return name
    names = list_prompt_names(project.prompts_dir)
    if len(names) == 1 and is_interactive(env, no_input):
        click.echo(f"Using prompt '{names[0]}'", err=True)
        return names[0]
    raise name_required(project)


def load_prompt(
    env: Environment, project: Config, name: str | None, no_input: bool
) -> PromptState:
    """Choose a prompt and read it from disk.

    Args:
        env: The process facts.
        project: The loaded project.
        name: The ``--name`` value, or None.
        no_input: Whether ``--no-input`` was given.

    Returns:
        The prompt as read, which may have load problems. Commands that change
        files call ``ensure_loadable`` on it.

    Raises:
        PromptverseError: If no name can be chosen or the prompt does not exist.
    """
    return read_prompt(project.prompts_dir, choose_prompt(env, project, name, no_input))


def require_option(
    env: Environment, value: str | None, flag: str, question: str, no_input: bool
) -> str:
    """Return a required option, asking for it when the command may ask.

    Args:
        env: The process facts.
        value: The option value, or None when it was not given.
        flag: The option name, such as ``--version``, for the error message.
        question: What to ask on a terminal.
        no_input: Whether ``--no-input`` was given.

    Returns:
        The value.

    Raises:
        PromptverseError: With ``E_MISSING_OPTION`` naming the flag when the value
            is missing and cannot be asked for.
    """
    if value is not None:
        return value
    if is_interactive(env, no_input):
        return str(click.prompt(question))
    raise PromptverseError(
        ErrorCode.MISSING_OPTION,
        f"missing required option {flag}",
        [f"pass {flag} VALUE"],
    )


def confirm(env: Environment, yes: bool, no_input: bool, details: list[str]) -> None:
    """Ask the user to confirm a risky change, or refuse when there is nobody to ask.

    With ``--yes`` nothing is shown or asked. On a terminal the details are printed
    to stderr and ``Proceed? [y/N]`` is asked, and an answer other than yes aborts
    with exit code 1. Without a terminal the command fails.

    Args:
        env: The process facts.
        yes: Whether ``--yes`` was given.
        no_input: Whether ``--no-input`` was given.
        details: The lines that explain what is about to happen.

    Raises:
        PromptverseError: With ``E_CONFIRMATION_REQUIRED`` when it cannot ask and
            ``--yes`` was not given.
        click.Abort: When the user declines.
    """
    if yes:
        return
    if not is_interactive(env, no_input):
        raise PromptverseError(
            ErrorCode.CONFIRMATION_REQUIRED,
            "this needs confirmation",
            [*details, "pass --yes to go ahead"],
        )
    for line in details:
        click.echo(line, err=True)
    click.confirm("Proceed?", default=False, abort=True)


DRY_RUN_MARK = "(dry run)"


def dry_run_text(summary: str, shown_plan: str) -> str:
    """Join the summary line of a dry run to its plan.

    The summary is written in the past tense, as it is after a real change, so it
    is marked, and nothing reads like it already happened.

    Args:
        summary: The summary line of the planned change.
        shown_plan: The rendered plan.

    Returns:
        ``(dry run) <summary>``, a newline, then the plan.
    """
    return f"{DRY_RUN_MARK} {summary}\n{shown_plan}"


def emit_warning(warning: str) -> None:
    """Print a warning to stderr, adding ``warning: `` when it has no prefix.

    Args:
        warning: The text, either already written as ``warning[CODE]: ...`` or plain.
    """
    click.echo(
        warning if warning.startswith("warning") else f"warning: {warning}", err=True
    )


def confirm_by_name(
    env: Environment, yes: bool, no_input: bool, name: str, details: list[str]
) -> None:
    """Make the user type a prompt's name before something drastic happens.

    With ``--yes`` nothing is asked. On a terminal the details are shown and the
    exact name must be typed. Without a terminal the command fails.

    Args:
        env: The process facts.
        yes: Whether ``--yes`` was given.
        no_input: Whether ``--no-input`` was given.
        name: The prompt name that must be typed.
        details: The lines that explain what is about to happen.

    Raises:
        PromptverseError: With ``E_CONFIRMATION_REQUIRED`` when it cannot ask and
            ``--yes`` was not given, or when the wrong name was typed.
    """
    if yes:
        return
    if not is_interactive(env, no_input):
        raise PromptverseError(
            ErrorCode.CONFIRMATION_REQUIRED,
            "this needs confirmation",
            [*details, "pass --yes to go ahead"],
        )
    for line in details:
        click.echo(line, err=True)
    typed = str(
        click.prompt(
            f"Type the prompt name ({name}) to confirm", default="", show_default=False
        )
    )
    if typed != name:
        raise PromptverseError(
            ErrorCode.CONFIRMATION_REQUIRED,
            "the name did not match, nothing was changed",
        )
