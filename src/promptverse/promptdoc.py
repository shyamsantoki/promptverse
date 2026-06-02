"""The front matter of PROMPT.md: what a prompt is for and what it takes."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from promptverse.changelog import END_MARKER, START_MARKER, update_changelog
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import Document, parse_document, render_document
from promptverse.model import Version
from promptverse.placeholders import PLACEHOLDER_NAME
from promptverse.store import PROMPT_FILE

KNOWN_KEYS = ("name", "purpose", "inputs", "outputs")


@dataclass(frozen=True)
class PromptInput:
    """A variable the application fills in, declared in PROMPT.md.

    Attributes:
        name: The placeholder name, as used in ``${name}``.
        description: What the variable holds, if given.
    """

    name: str
    description: str | None = None


@dataclass(frozen=True)
class PromptInfo:
    """The description of a prompt, read from PROMPT.md.

    Every field is optional. The directory name, not ``name``, identifies the prompt.

    Attributes:
        name: A display name.
        purpose: What the prompt is for.
        inputs: The variables the prompt expects.
        outputs: What the prompt is expected to produce.
        unknown_keys: Front matter keys the tool does not know, in file order.
    """

    name: str | None
    purpose: str | None
    inputs: tuple[PromptInput, ...]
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


def _parse_input(item: object, index: int, source: str) -> PromptInput:
    """Read one entry of the ``inputs`` list.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is not a mapping with a text name
            and, when given, a text description.
    """
    key = f"inputs[{index}]"
    if not isinstance(item, dict):
        raise _field_error(source, key, "must be a mapping with a name")
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        raise _field_error(source, f"{key}.name", "must be non-empty text")
    description = item.get("description")
    if description is not None and not isinstance(description, str):
        raise _field_error(source, f"{key}.description", "must be text")
    return PromptInput(name=name, description=description)


def _read_inputs(meta: Mapping[str, object], source: str) -> tuple[PromptInput, ...]:
    """Read the optional ``inputs`` list.

    Returns:
        The declared inputs, or an empty tuple if the field is absent or empty.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is not a list of valid entries.
    """
    value = meta.get("inputs")
    if value is None:
        return ()
    if not isinstance(value, list):
        raise _field_error(source, "inputs", "must be a list")
    return tuple(_parse_input(item, index, source) for index, item in enumerate(value))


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
        inputs=_read_inputs(meta, source),
        outputs=_text_list(meta, "outputs", source),
        unknown_keys=tuple(key for key in meta if key not in KNOWN_KEYS),
    )


def _info_to_meta(info: PromptInfo) -> dict[str, object]:
    """Turn a PromptInfo into front matter fields, leaving out the empty ones.

    Args:
        info: The description to write.

    Returns:
        The fields in the documented order: name, purpose, inputs, outputs.
    """
    meta: dict[str, object] = {}
    if info.name:
        meta["name"] = info.name
    if info.purpose:
        meta["purpose"] = info.purpose
    if info.inputs:
        meta["inputs"] = [
            {"name": item.name, "description": item.description}
            if item.description
            else {"name": item.name}
            for item in info.inputs
        ]
    if info.outputs:
        meta["outputs"] = list(info.outputs)
    return meta


def render_prompt_md(info: PromptInfo, versions: Iterable[Version]) -> str:
    """Write a new PROMPT.md: the front matter, then the changelog region.

    Args:
        info: The description of the prompt. Empty fields are not written.
        versions: The versions to list in the changelog.

    Returns:
        The file text, whose changelog is already current.
    """
    skeleton = render_document(
        Document(meta=_info_to_meta(info), body=f"{START_MARKER}\n{END_MARKER}\n")
    )
    text = update_changelog(skeleton, versions, PROMPT_FILE)
    if text is None:
        raise ValueError("the skeleton always holds one pair of changelog markers")
    return text


def parse_input_option(text: str) -> PromptInput:
    """Read one ``--input NAME[:DESC]`` value, or an answer typed at the prompt.

    Args:
        text: ``name`` or ``name: description``. Only the first colon splits.

    Returns:
        The input, with the description None when none was given.

    Raises:
        ValueError: If the name is empty or is not a valid placeholder name, since
            such an input could never match a variable in a prompt.
    """
    name, _, description = text.partition(":")
    name = name.strip()
    if not PLACEHOLDER_NAME.fullmatch(name):
        raise ValueError(
            f"'{name}' is not a valid input name, use letters, digits and underscores"
        )
    return PromptInput(name, description.strip() or None)
