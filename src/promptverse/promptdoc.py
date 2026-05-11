"""The front matter of PROMPT.md: what a prompt is for and what it takes."""

from collections.abc import Mapping
from dataclasses import dataclass

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document

KNOWN_KEYS = ("name", "purpose", "inputs", "outputs")


@dataclass(frozen=True)
class PromptInfo:
    """The description of a prompt, read from PROMPT.md.

    Every field is optional. The directory name, not ``name``, identifies the prompt.

    Attributes:
        name: A display name.
        purpose: What the prompt is for.
        outputs: What the prompt is expected to produce.
        unknown_keys: Front matter keys the tool does not know, in file order.
    """

    name: str | None
    purpose: str | None
    outputs: tuple[str, ...]
    unknown_keys: tuple[str, ...]


def _field_error(source: str, key: str, problem: str) -> PromptverseError:
    """Build the ``E_FIELD`` error for a field with a wrong type or value."""
    return PromptverseError(ErrorCode.FIELD, f"{source}: field '{key}' {problem}")


def _optional_text(meta: Mapping[str, object], key: str, source: str) -> str | None:
    """Read a field that may be absent and must be text when present.

    Returns:
        The text, or None if the field is absent or empty.

    Raises:
        PromptverseError: With ``E_FIELD`` if the value is not text.
    """
    value = meta.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _field_error(source, key, f"must be text, not {type(value).__name__}")
    return value


def _text_list(meta: Mapping[str, object], key: str, source: str) -> tuple[str, ...]:
    """Read a field that may be absent and must be a list of text when present.

    Returns:
        The items, or an empty tuple if the field is absent or empty.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is not a list of text values.
    """
    value = meta.get(key)
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise _field_error(source, key, "must be a list of text values")
    return tuple(value)


def parse_prompt_info(text: str, source: str) -> PromptInfo:
    """Read the front matter of a PROMPT.md file.

    Args:
        text: The whole file.
        source: A name for the file, used in error messages.

    Returns:
        The description of the prompt.

    Raises:
        PromptverseError: With ``E_FRONTMATTER`` if the front matter is broken, or
            ``E_FIELD`` if a known field has the wrong type.
    """
    meta = parse_document(text, source).meta
    return PromptInfo(
        name=_optional_text(meta, "name", source),
        purpose=_optional_text(meta, "purpose", source),
        outputs=_text_list(meta, "outputs", source),
        unknown_keys=tuple(key for key in meta if key not in KNOWN_KEYS),
    )
