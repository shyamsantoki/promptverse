"""The VERSION pointer and the TAGS file: how they are read and written."""

from collections.abc import Mapping

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.hashing import normalize_newlines
from promptverse.ids import is_valid_id
from promptverse.resolve import validate_tag_name


def parse_active(text: str) -> str | None:
    """Read the text of a VERSION file.

    Args:
        text: The file content.

    Returns:
        The active version ID, or None when the file is empty or only whitespace.
        The ID is not checked here, so ``validate`` can report one that names no
        existing version.
    """
    stripped = normalize_newlines(text).strip()
    return stripped or None


def render_active(version_id: str | None) -> str:
    """Write the text of a VERSION file.

    Args:
        version_id: The active version ID, or None for no active version.

    Returns:
        The ID and a newline, or an empty string.
    """
    return f"{version_id}\n" if version_id else ""


def _bad_line(source: str, line_number: int, problem: str) -> PromptverseError:
    """Build the error for a TAGS line that cannot be used.

    Args:
        source: A name for the file, used as the message prefix.
        line_number: The 1-based line number.
        problem: What is wrong with the line.

    Returns:
        An ``E_TAGS_FORMAT`` error ready to be raised.
    """
    return PromptverseError(ErrorCode.TAGS_FORMAT, f"{source}:{line_number}: {problem}")


def _parse_tag_line(line: str, line_number: int, source: str) -> tuple[str, str]:
    """Split one TAGS line into a tag and a version ID, checking both.

    Args:
        line: A non-blank line.
        line_number: The 1-based line number, for messages.
        source: A name for the file, used in messages.

    Returns:
        The tag name and the version ID.

    Raises:
        PromptverseError: With ``E_TAGS_FORMAT`` if the line is malformed.
    """
    parts = line.split(" ")
    if len(parts) != 2 or not all(parts):
        raise _bad_line(
            source, line_number, "expected '<tag> <version-id>' with one space"
        )
    tag, version_id = parts
    try:
        validate_tag_name(tag)
    except PromptverseError as err:
        raise _bad_line(source, line_number, err.message) from err
    if not is_valid_id(version_id):
        raise _bad_line(
            source, line_number, f"'{version_id}' is not a valid version ID"
        )
    return tag, version_id


def parse_tags(text: str, source: str = "TAGS") -> dict[str, str]:
    """Read the text of a TAGS file.

    Args:
        text: The file content. Blank lines are ignored and there are no comments.
        source: A name for the file, used in error messages.

    Returns:
        Tag names mapped to version IDs.

    Raises:
        PromptverseError: With ``E_TAGS_FORMAT`` for a malformed line, an invalid
            tag name or ID, or a tag that appears twice.
    """
    tags: dict[str, str] = {}
    for line_number, line in enumerate(normalize_newlines(text).split("\n"), start=1):
        if not line.strip():
            continue
        tag, version_id = _parse_tag_line(line, line_number, source)
        if tag in tags:
            raise _bad_line(source, line_number, f"tag '{tag}' appears twice")
        tags[tag] = version_id
    return tags


def render_tags(tags: Mapping[str, str]) -> str:
    """Write the text of a TAGS file.

    Args:
        tags: Tag names mapped to version IDs.

    Returns:
        One ``<tag> <version-id>`` line per tag, sorted by tag, each ending in a
        newline. Empty when there are no tags, in which case the file is deleted.
    """
    return "".join(f"{tag} {tags[tag]}\n" for tag in sorted(tags))
