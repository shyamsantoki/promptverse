"""The canonical hash that seals a version."""

import hashlib
import json
import math
from collections.abc import Mapping

from promptverse.errors import ErrorCode, PromptverseError


def normalize_newlines(text: str) -> str:
    """Convert CRLF and lone CR line endings to LF.

    Args:
        text: Text read from a file, possibly with Windows or old Mac newlines.

    Returns:
        The text with only LF line endings.
    """
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _bad_value(path: str, reason: str) -> PromptverseError:
    """Build the error for a config value that cannot be hashed.

    Args:
        path: Where the value sits, for example ``config.stop[1]``.
        reason: Why it was rejected.

    Returns:
        An ``E_CONFIG_VALUE`` error ready to be raised.
    """
    return PromptverseError(
        ErrorCode.CONFIG_VALUE,
        f"{path}: {reason}",
        ["config values must be strings, numbers, booleans, null, lists or mappings"],
    )


def _check_mapping(value: dict[object, object], path: str) -> None:
    """Check that every key is a string and every value is JSON compatible.

    Args:
        value: The mapping to check.
        path: Where the mapping sits, used in error messages.

    Raises:
        PromptverseError: If a key is not a string or a value is not compatible.
    """
    for key, item in value.items():
        if not isinstance(key, str):
            raise _bad_value(path, f"key {key!r} is not a string")
        check_json_value(item, f"{path}.{key}")


def check_json_value(value: object, path: str = "config") -> None:
    """Check that a parsed value survives a JSON round trip unchanged.

    YAML can load dates, sets, bytes and non-string keys. ``json.dumps`` would
    either fail on them or quietly change them, which would make the hash depend
    on how a value was spelled, so they are rejected up front.

    Args:
        value: The parsed value to check.
        path: Where the value sits, used in error messages.

    Raises:
        PromptverseError: With ``E_CONFIG_VALUE`` if anything is not JSON compatible.
    """
    if isinstance(value, float) and not math.isfinite(value):
        raise _bad_value(path, "NaN and infinity are not valid JSON")
    if value is None or isinstance(value, str | int | float):
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            check_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        _check_mapping(value, path)
        return
    raise _bad_value(path, f"{type(value).__name__} is not JSON compatible")


def compute_hash(body: str, config: Mapping[str, object] | None) -> str:
    """Compute the sha256 that seals a version.

    Only the body and ``config`` are hashed. ``type``, ``message``, ``parent`` and
    the seal fields are left out, so a command can rewrite ``parent`` without
    breaking a seal. The hash is built from parsed values, not file bytes, so
    reformatting the front matter never changes it.

    Args:
        body: The version body. Newlines are normalized first.
        config: The ``config`` mapping, or None when the version has none.

    Returns:
        The digest as 64 lowercase hex characters.

    Raises:
        PromptverseError: If ``config`` holds a value that is not JSON compatible.
    """
    settings = dict(config or {})
    check_json_value(settings)
    payload = json.dumps(
        {"body": normalize_newlines(body), "config": settings},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
