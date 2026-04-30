"""The changelog region of PROMPT.md, regenerated from the version files."""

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
