"""The add command: create a new prompt with a draft root version."""

import sys
from collections.abc import Sequence
from pathlib import Path

import click

from promptverse.apply import apply_plan, default_token
from promptverse.authoring import (
    DEFAULT_MESSAGE,
    default_title,
    plan_add,
    require_new_prompt,
)
from promptverse.cli.env import Environment, is_interactive
from promptverse.cli.options import common_options, mutating_options
from promptverse.cli.project import emit_warning, load_project
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.plan import render_plan, show_path
from promptverse.promptdoc import PromptInfo, PromptInput, parse_input_option
from promptverse.store import ACTIVE_FILE, PROMPT_FILE, VERSION_SUFFIX, prompt_path
from promptverse.template import TEMPLATE_BODY

STDIN_PATH = Path("-")


def _require_name(name: str | None, interactive: bool) -> str:
    """Return the prompt name, asking for it when allowed.

    Args:
        name: The ``--name`` value, or None.
        interactive: Whether questions may be asked.

    Returns:
        The name.

    Raises:
        PromptverseError: With ``E_MISSING_OPTION`` if it is missing and cannot be
            asked for.
    """
    if name is not None:
        return name
    if interactive:
        return str(click.prompt("Prompt name"))
    raise PromptverseError(
        ErrorCode.MISSING_OPTION, "missing required option --name", ["pass --name NAME"]
    )


def _ask_repeated(label: str) -> list[str]:
    """Ask the same question until the answer is blank.

    Args:
        label: The question to show.

    Returns:
        The non-blank answers, in order.
    """
    answers: list[str] = []
    while True:
        answer = str(click.prompt(label, default="", show_default=False)).strip()
        if not answer:
            return answers
        answers.append(answer)


def _parse_inputs(values: Sequence[str]) -> tuple[PromptInput, ...]:
    """Parse ``--input`` values, reporting a bad one as a usage error.

    Args:
        values: The ``NAME[:DESC]`` texts.

    Returns:
        The inputs, in order.

    Raises:
        click.BadParameter: If a value does not start with a usable name.
    """
    try:
        return tuple(parse_input_option(value) for value in values)
    except ValueError as err:
        raise click.BadParameter(str(err), param_hint="--input") from err


def _read_stdin() -> str:
    """Read all of standard input as UTF-8, whatever the locale says.

    ``click.get_text_stream`` is deprecated and goes away in Click 9. Reading the
    bytes also makes standard input behave like ``--from-file FILE``: a byte order
    mark is dropped and invalid UTF-8 is a usage error.

    Returns:
        The text.

    Raises:
        click.BadParameter: If the input is not valid UTF-8.
    """
    try:
        return sys.stdin.buffer.read().decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise click.BadParameter(
            f"standard input is not UTF-8: {err}", param_hint="--from-file"
        ) from err


def _read_body(from_file: Path | None, text: str | None) -> str:
    """Pick the body of the new root version.

    Args:
        from_file: The ``--from-file`` path, where ``-`` means standard input.
        text: The ``--text`` value.

    Returns:
        The file or text, or the template body when neither was given.

    Raises:
        click.UsageError: If both were given.
        click.BadParameter: If the file cannot be read as UTF-8.
    """
    if from_file is not None and text is not None:
        raise click.UsageError("use either --from-file or --text, not both")
    if text is not None:
        return text if text.endswith("\n") or not text else f"{text}\n"
    if from_file is None:
        return TEMPLATE_BODY
    if from_file == STDIN_PATH:
        return _read_stdin()
    try:
        return from_file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as err:
        raise click.BadParameter(
            f"cannot read {from_file}: {err}", param_hint="--from-file"
        ) from err


def _require_body_to_activate(
    activate: bool, from_file: Path | None, text: str | None
) -> None:
    """Refuse ``--activate`` when no real body was given.

    The template text can never be activated, so the command fails before it asks
    any question.

    Args:
        activate: Whether ``--activate`` was given.
        from_file: The ``--from-file`` value.
        text: The ``--text`` value.

    Raises:
        PromptverseError: With ``E_UNEDITED_TEMPLATE`` when there is no body.
    """
    if activate and from_file is None and text is None:
        raise PromptverseError(
            ErrorCode.UNEDITED_TEMPLATE,
            "--activate needs the prompt text, not the template",
            ["pass --from-file PATH or --text TEXT"],
        )


def _collect_info(
    name: str,
    interactive: bool,
    title: str | None,
    description: str | None,
    inputs: Sequence[str],
    outputs: Sequence[str],
) -> PromptInfo:
    """Gather the PROMPT.md description from the options and, when allowed, questions.

    A question is only asked for what the options left out.

    Args:
        name: The prompt name, which gives the default title.
        interactive: Whether questions may be asked.
        title: The ``--title`` value.
        description: The ``--description`` value.
        inputs: The ``--input`` values.
        outputs: The ``--output`` values.

    Returns:
        The description for the new PROMPT.md.
    """
    if interactive:
        if title is None:
            title = str(click.prompt("Title", default=default_title(name)))
        if description is None:
            description = str(
                click.prompt("Description", default="", show_default=False)
            )
        if not inputs:
            inputs = _ask_repeated("Input (name: description, blank to finish)")
        if not outputs:
            outputs = _ask_repeated("Output (blank to finish)")
    return PromptInfo(
        name=title if title is not None else default_title(name),
        purpose=description or None,
        inputs=_parse_inputs(inputs),
        outputs=tuple(outputs),
        unknown_keys=(),
    )


def _ask_message(message: str | None, interactive: bool) -> str:
    """Return the root version's message, asking for it when allowed.

    Args:
        message: The ``-m`` value, or None.
        interactive: Whether questions may be asked.

    Returns:
        The message, or ``Initial version`` when none was given or asked for.
    """
    if message is not None:
        return message
    if interactive:
        return str(click.prompt("Message", default=DEFAULT_MESSAGE))
    return DEFAULT_MESSAGE


@click.command(name="add")
@click.option("--name", metavar="NAME", help="Name of the new prompt.")
@click.option("--title", help="Display title. Defaults to the name with spaces.")
@click.option("--description", help="What the prompt is for.")
@click.option(
    "--input",
    "inputs",
    multiple=True,
    metavar="NAME[:DESC]",
    help="A variable the prompt takes. Repeat for several.",
)
@click.option(
    "--output", "outputs", multiple=True, help="What the prompt produces. Repeat."
)
@click.option("-m", "--message", help="Message of the root version.")
@click.option(
    "--from-file",
    "from_file",
    type=click.Path(path_type=Path, dir_okay=False, allow_dash=True),
    help="Read the prompt text from a file, or from standard input with -.",
)
@click.option("--text", help="The prompt text.")
@click.option(
    "--activate",
    is_flag=True,
    help="Seal and activate the root, with the checks of upgrade.",
)
@common_options
@mutating_options
@click.pass_obj
def add_command(
    env: Environment,
    name: str | None,
    title: str | None,
    description: str | None,
    inputs: tuple[str, ...],
    outputs: tuple[str, ...],
    message: str | None,
    from_file: Path | None,
    text: str | None,
    activate: bool,
    config: Path | None,
    no_input: bool,
    no_color: bool,
    dry_run: bool,
    quiet: bool,
) -> None:
    """Create a new prompt with a draft root version, PROMPT.md and an empty VERSION."""
    interactive = is_interactive(env, no_input) and from_file != STDIN_PATH
    project = load_project(env, config)
    chosen = _require_name(name, interactive)
    require_new_prompt(chosen, prompt_path(project.prompts_dir, chosen).exists())
    _require_body_to_activate(activate, from_file, text)
    info = _collect_info(chosen, interactive, title, description, inputs, outputs)
    root_message = _ask_message(message, interactive)
    new = plan_add(
        project.prompts_dir,
        chosen,
        info,
        root_message,
        _read_body(from_file, text),
        env.clock.now(),
        default_token(),
        exists=False,
        activate=activate,
    )
    for warning in new.warnings:
        emit_warning(warning)
    if dry_run:
        click.echo(render_plan(new.preview, project.root))
        return
    apply_plan(new.plan, project.prompts_dir)
    if quiet:
        return
    final = project.prompts_dir / chosen
    version_path = final / f"{new.version_id}{VERSION_SUFFIX}"
    click.echo(f"Created prompt '{chosen}'")
    for path in (final / PROMPT_FILE, version_path, final / ACTIVE_FILE):
        click.echo(f"  {show_path(path, project.root)}")
    if new.activated:
        click.echo(f"upgrade: none -> {new.version_id} (sealed)")
        return
    edited = show_path(version_path, project.root)
    click.echo(f"Edit {edited}, then run: prompt upgrade --name {chosen}")
