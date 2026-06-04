"""The add command: create a new prompt with a draft root version."""

from collections.abc import Sequence
from pathlib import Path

import click

from promptverse.authoring import (
    TEMPLATE_BODY,
)
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.promptdoc import PromptInput, parse_input_option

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
        return click.get_text_stream("stdin").read()
    try:
        return from_file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as err:
        raise click.BadParameter(
            f"cannot read {from_file}: {err}", param_hint="--from-file"
        ) from err
