"""Data types for prompts and versions, and checks on their fields."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import Document
from promptverse.hashing import check_json_value
from promptverse.ids import is_valid_id

ROOT_PARENT = "ROOT"
ROOT_TYPE = "initial"

REQUIRED_FIELDS = ("type", "message", "parent")

KNOWN_FIELDS = (*REQUIRED_FIELDS, "config", "sha256", "sealed_at")

TYPE_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,23}")
MESSAGE_MAX_LENGTH = 200
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")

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


def _field_error(source: str, name: str, problem: str) -> PromptverseError:
    """Build the error for a field with a wrong type or value.

    Args:
        source: A name for the file, used as the message prefix.
        name: The field name.
        problem: What is wrong, as a phrase that follows the field name.

    Returns:
        An ``E_FIELD`` error ready to be raised.
    """
    return PromptverseError(ErrorCode.FIELD, f"{source}: field '{name}' {problem}")


def _text_field(meta: Mapping[str, object], name: str, source: str) -> str:
    """Read a field that must be text.

    Args:
        meta: The front matter fields.
        name: The field to read. It must be present.
        source: A name for the file, used in error messages.

    Returns:
        The field value.

    Raises:
        PromptverseError: With ``E_FIELD`` if the value is not text.
    """
    value = meta[name]
    if not isinstance(value, str):
        raise _field_error(source, name, f"must be text, not {type(value).__name__}")
    return value


def _check_type(value: str, source: str) -> str:
    """Check the ``type`` field.

    Args:
        value: The field value.
        source: A name for the file, used in error messages.

    Returns:
        The value, unchanged.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is not ``initial`` or a type name.
    """
    if value != ROOT_TYPE and not TYPE_PATTERN.fullmatch(value):
        raise _field_error(
            source, "type", f"must be lower case letters, digits, _ or -, not '{value}'"
        )
    return value


def _check_message(value: str, source: str) -> str:
    """Check the ``message`` field.

    Args:
        value: The field value.
        source: A name for the file, used in error messages.

    Returns:
        The value, unchanged.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is empty, too long or multi-line.
    """
    if not value.strip() or "\n" in value:
        raise _field_error(source, "message", "must be one non-empty line")
    if len(value) > MESSAGE_MAX_LENGTH:
        problem = f"is {len(value)} characters, the limit is {MESSAGE_MAX_LENGTH}"
        raise _field_error(source, "message", problem)
    return value


def _parse_parent(value: str, source: str) -> str | None:
    """Check the ``parent`` field.

    Args:
        value: The field value.
        source: A name for the file, used in error messages.

    Returns:
        None for the root, otherwise the parent's version ID.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is neither ROOT nor a version ID.
    """
    if value == ROOT_PARENT:
        return None
    if not is_valid_id(value):
        raise _field_error(
            source, "parent", f"must be ROOT or a version ID, not '{value}'"
        )
    return value


def _config_field(
    meta: Mapping[str, object], source: str
) -> Mapping[str, object] | None:
    """Read the optional ``config`` field.

    Args:
        meta: The front matter fields.
        source: A name for the file, used in error messages.

    Returns:
        The settings mapping, or None when the field is absent or empty.

    Raises:
        PromptverseError: With ``E_FIELD`` if it is not a mapping, or
            ``E_CONFIG_VALUE`` if a value inside it is not JSON compatible.
    """
    value = meta.get("config")
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _field_error(
            source, "config", f"must be a mapping, not {type(value).__name__}"
        )
    try:
        check_json_value(value)
    except PromptverseError as err:
        raise PromptverseError(err.code, f"{source}: {err.message}", err.hints) from err
    return value


def _seal_fields(
    meta: Mapping[str, object], source: str
) -> tuple[str | None, str | None]:
    """Read the ``sha256`` and ``sealed_at`` fields, which go together.

    Args:
        meta: The front matter fields.
        source: A name for the file, used in error messages.

    Returns:
        The hash and the seal time, or ``(None, None)`` for a draft.

    Raises:
        PromptverseError: With ``E_SEAL_PARTIAL`` if only one of them is present,
            or ``E_FIELD`` if a value is not a lower case hex digest or an ID.
    """
    has_hash = meta.get("sha256") is not None
    has_time = meta.get("sealed_at") is not None
    if not has_hash and not has_time:
        return None, None
    if has_hash != has_time:
        present, absent = (
            ("sha256", "sealed_at") if has_hash else ("sealed_at", "sha256")
        )
        raise PromptverseError(
            ErrorCode.SEAL_PARTIAL,
            f"{source}: has {present} but not {absent}",
            ["a sealed version has both fields, a draft has neither"],
        )
    digest = _text_field(meta, "sha256", source)
    sealed_at = _text_field(meta, "sealed_at", source)
    if not SHA256_PATTERN.fullmatch(digest):
        raise _field_error(source, "sha256", "must be 64 lower case hex characters")
    if not is_valid_id(sealed_at):
        raise _field_error(
            source,
            "sealed_at",
            f"must be a UTC timestamp like 20251130T190234Z, not '{sealed_at}'",
        )
    return digest, sealed_at


def version_from_document(version_id: str, document: Document, source: str) -> Version:
    """Turn a parsed version file into a validated Version.

    Args:
        version_id: The ID from the file name.
        document: The parsed front matter and body.
        source: A name for the file, used in error messages.

    Returns:
        The version.

    Raises:
        PromptverseError: With ``E_FIELD`` if a required field is missing or has a
            wrong type or value.
    """
    require_fields(document.meta, source)
    digest, sealed_at = _seal_fields(document.meta, source)
    return Version(
        id=version_id,
        type=_check_type(_text_field(document.meta, "type", source), source),
        message=_check_message(_text_field(document.meta, "message", source), source),
        parent=_parse_parent(_text_field(document.meta, "parent", source), source),
        body=document.body,
        config=_config_field(document.meta, source),
        sha256=digest,
        sealed_at=sealed_at,
        extra={k: v for k, v in document.meta.items() if k not in KNOWN_FIELDS},
    )


def version_to_document(version: Version) -> Document:
    """Turn a Version back into front matter fields and a body.

    Fields come out in the documented order: type, message, parent, config, then
    the seal fields, then any unknown fields. Absent optional fields are left out.

    Args:
        version: The version to write.

    Returns:
        A document ready for ``render_document``.
    """
    meta: dict[str, object] = {
        "type": version.type,
        "message": version.message,
        "parent": version.parent if version.parent is not None else ROOT_PARENT,
    }
    if version.config is not None:
        meta["config"] = dict(version.config)
    if version.sha256 is not None:
        meta["sha256"] = version.sha256
    if version.sealed_at is not None:
        meta["sealed_at"] = version.sealed_at
    meta.update(version.extra)
    return Document(meta=meta, body=version.body)
