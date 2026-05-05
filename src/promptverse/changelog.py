"""The changelog region of PROMPT.md, regenerated from the version files."""

from collections.abc import Iterable

from promptverse.frontmatter import BOM, split_front_matter
from promptverse.hashing import normalize_newlines
from promptverse.ids import parse_id
from promptverse.model import ROOT_PARENT, Version

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"
START_MARKER = "<!-- changelog:start -->"
END_MARKER = "<!-- changelog:end -->"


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


def replace_region(text: str, content: str) -> str | None:
    """Put new lines between the changelog markers and leave the rest alone.

    Each marker must appear exactly once, start before end. Anything else is
    treated as missing, because guessing which pair to use could overwrite
    text the author wrote.

    Args:
        text: The text that holds the markers.
        content: The lines to place between them, without a trailing newline.

    Returns:
        The updated text, or None if the markers are missing or unusable.
    """
    if text.count(START_MARKER) != 1 or text.count(END_MARKER) != 1:
        return None
    start = text.index(START_MARKER) + len(START_MARKER)
    end = text.index(END_MARKER)
    if end < start:
        return None
    middle = f"\n{content}\n" if content else "\n"
    return text[:start] + middle + text[end:]


def update_changelog(text: str, versions: Iterable[Version], source: str) -> str | None:
    """Regenerate the changelog region of a PROMPT.md file.

    The front matter is checked and copied through untouched, and markers are
    only looked for below it, so a marker mentioned in a field is not mistaken
    for the real one. The result uses LF newlines and has no BOM.

    Args:
        text: The whole PROMPT.md file.
        versions: The versions of the prompt.
        source: A name for the file, used in error messages.

    Returns:
        The updated file text, or None if the markers are missing or unusable.

    Raises:
        PromptverseError: With ``E_FRONTMATTER`` if the front matter is broken.
    """
    normalized = normalize_newlines(text.removeprefix(BOM))
    _, body = split_front_matter(normalized, source)
    head = normalized[: len(normalized) - len(body)]
    updated = replace_region(body, render_changelog(versions))
    return None if updated is None else head + updated
