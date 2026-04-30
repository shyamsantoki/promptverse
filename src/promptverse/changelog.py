"""The changelog region of PROMPT.md, regenerated from the version files."""

from collections.abc import Iterable

from promptverse.ids import parse_id
from promptverse.model import ROOT_PARENT, Version

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"


def render_line(version: Version) -> str:
    """Write the changelog line for one version.

    The time comes from the version ID, always in UTC, so the committed text
    does not depend on where the tool runs.

    Args:
        version: The version to describe.

    Returns:
        A line like ``ROOT -> 20251130T190234Z (2025-11-30 19:02 UTC) [initial]: msg``.
    """
    parent = version.parent if version.parent is not None else ROOT_PARENT
    moment = parse_id(version.id).strftime(TIMESTAMP_FORMAT)
    return (
        f"{parent} -> {version.id} ({moment} UTC) [{version.type}]: {version.message}"
    )


def render_changelog(versions: Iterable[Version]) -> str:
    """Write the changelog lines for every version.

    Args:
        versions: The versions of one prompt, in any order.

    Returns:
        One line per version, ordered by version ID ascending and joined by
        newlines, with no trailing newline. Empty when there are no versions.
    """
    ordered = sorted(versions, key=lambda version: version.id)
    return "\n".join(render_line(version) for version in ordered)
