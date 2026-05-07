"""The VERSION pointer and the TAGS file: how they are read and written."""

from promptverse.hashing import normalize_newlines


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
