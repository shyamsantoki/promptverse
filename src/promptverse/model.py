"""Data types for prompts and versions, and checks on their fields."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from promptverse.errors import ErrorCode, PromptverseError

ROOT_PARENT = "ROOT"
ROOT_TYPE = "initial"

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


@dataclass(frozen=True)
class Version:
    """One version of a prompt: a full snapshot of its text.

    Attributes:
        id: The version ID, which is also the file name without ``.md``.
        type: ``initial`` for the root, otherwise one of the configured types.
        message: A one line description of the change.
        parent: The parent version's ID, or None for the root.
        body: The prompt text, with LF newlines.
        config: Settings that travel with the prompt, or None when there are none.
        sha256: The seal hash, or None for a draft.
        sealed_at: When the version was sealed, as an ID-format timestamp, or None.
        extra: Unknown front matter fields, kept so a rewrite loses nothing.
    """

    id: str
    type: str
    message: str
    parent: str | None
    body: str
    config: Mapping[str, object] | None = None
    sha256: str | None = None
    sealed_at: str | None = None
    extra: Mapping[str, object] = field(default_factory=dict)

    @property
    def is_root(self) -> bool:
        """Tell whether this is the first version of its prompt."""
        return self.parent is None

    @property
    def is_sealed(self) -> bool:
        """Tell whether the version carries a seal, so its content is locked."""
        return self.sha256 is not None
