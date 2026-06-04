"""The add command: create a new prompt with a draft root version."""

from pathlib import Path

import click

from promptverse.errors import ErrorCode, PromptverseError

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
