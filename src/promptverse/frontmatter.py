"""Reading and writing files that start with a YAML front matter block."""

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.hashing import normalize_newlines

DELIMITER = "---"
BOM = "﻿"


def _bad_frontmatter(source: str, reason: str) -> PromptverseError:
    """Build the error for a file with broken front matter.

    Args:
        source: A name for the file, used as the message prefix.
        reason: What is wrong with it.

    Returns:
        An ``E_FRONTMATTER`` error ready to be raised.
    """
    return PromptverseError(ErrorCode.FRONTMATTER, f"{source}: {reason}")


def _find_closing(lines: list[str]) -> int | None:
    """Find the line that closes the front matter.

    Args:
        lines: The file split into lines, with the opening delimiter first.

    Returns:
        The index of the first later line that is the delimiter, ignoring
        trailing spaces and tabs, or None when there is none.
    """
    return next(
        (
            index
            for index in range(1, len(lines))
            if lines[index].rstrip(" \t") == DELIMITER
        ),
        None,
    )


def split_front_matter(text: str, source: str) -> tuple[str, str]:
    """Split a file into its front matter text and its body.

    The body is everything after the blank separator line, so it may contain
    delimiter lines of its own. A missing separator is an error, because
    guessing where the body starts would change its hash.

    Args:
        text: The whole file. A leading BOM is dropped and newlines are normalized.
        source: A name for the file, used in error messages.

    Returns:
        The YAML text between the delimiters and the body, verbatim.

    Raises:
        PromptverseError: With ``E_FRONTMATTER`` if the delimiters or the
            separator line are missing.
    """
    lines = normalize_newlines(text.removeprefix(BOM)).split("\n")
    if lines[0] != DELIMITER:
        raise _bad_frontmatter(source, "line 1 must be exactly '---'")
    closing = _find_closing(lines)
    if closing is None:
        raise _bad_frontmatter(source, "front matter is not closed by a '---' line")
    has_separator = closing + 2 < len(lines) and lines[closing + 1] == ""
    if not has_separator:
        raise _bad_frontmatter(source, "the line after the closing '---' must be empty")
    return "\n".join(lines[1:closing]), "\n".join(lines[closing + 2 :])
