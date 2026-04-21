"""Data types for prompts and versions, and checks on their fields."""

from collections.abc import Mapping

from promptverse.errors import ErrorCode, PromptverseError

REQUIRED_FIELDS = ("type", "message", "parent")

FIELDS_HINT = "a version file needs type, message and parent in its front matter"


def missing_fields(meta: Mapping[str, object]) -> list[str]:
    """List the required version fields that are absent or empty.

    A field written with no value, such as ``type:``, loads as None and counts
    as missing, because there is nothing to use.

    Args:
        meta: The front matter fields of a version file.

    Returns:
        The missing field names, in the order of ``REQUIRED_FIELDS``.
    """
    return [name for name in REQUIRED_FIELDS if meta.get(name) is None]


def require_fields(meta: Mapping[str, object], source: str) -> None:
    """Fail when a version file lacks required fields, naming all of them.

    Args:
        meta: The front matter fields of a version file.
        source: A name for the file, used as the message prefix.

    Raises:
        PromptverseError: With ``E_FIELD`` listing every missing field at once,
            so the author fixes them in one pass.
    """
    missing = missing_fields(meta)
    if not missing:
        return
    noun = "field" if len(missing) == 1 else "fields"
    raise PromptverseError(
        ErrorCode.FIELD,
        f"{source}: missing required {noun}: {', '.join(missing)}",
        [FIELDS_HINT],
    )
