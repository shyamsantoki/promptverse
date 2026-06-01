"""Reading and writing files that start with a YAML front matter block."""

from collections.abc import Mapping
from dataclasses import dataclass

import yaml

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.hashing import normalize_newlines

DELIMITER = "---"
BOM = "\ufeff"

# Messages can be 200 characters. A huge width stops YAML from wrapping them.
YAML_WIDTH = 1_000_000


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


@dataclass(frozen=True)
class Document:
    """A file split into its front matter fields and its body.

    Attributes:
        meta: The front matter fields, in file order.
        body: The text after the separator line, with LF newlines.
    """

    meta: Mapping[str, object]
    body: str


def _load_mapping(yaml_text: str, source: str) -> dict[str, object]:
    """Load YAML text that must be a mapping with string keys.

    An empty block, or one that only holds comments, means no fields. A file
    that needs fields reports the missing ones itself, which gives a clearer
    message than a front matter error would.

    Args:
        yaml_text: The text between the delimiters.
        source: A name for the file, used in error messages.

    Returns:
        The parsed fields, in file order. Empty for an empty block.

    Raises:
        PromptverseError: With ``E_FRONTMATTER`` if the YAML is invalid, is not a
            mapping, or has a key that is not a string.
    """
    try:
        loaded: object = yaml.safe_load(yaml_text)
    except yaml.YAMLError as err:
        raise _bad_frontmatter(
            source, f"front matter is not valid YAML ({err})"
        ) from err
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise _bad_frontmatter(source, "front matter must be a mapping of fields")
    for key in loaded:
        if not isinstance(key, str):
            raise _bad_frontmatter(source, f"field name {key!r} is not a string")
    return loaded


def parse_document(text: str, source: str) -> Document:
    """Parse a file into front matter fields and a body.

    YAML is read with ``safe_load`` only, so nothing in a prompt file can run code.

    Args:
        text: The whole file.
        source: A name for the file, used in error messages.

    Returns:
        The fields and the body.

    Raises:
        PromptverseError: With ``E_FRONTMATTER`` if the file breaks the format.
    """
    yaml_text, body = split_front_matter(text, source)
    return Document(meta=_load_mapping(yaml_text, source), body=body)


def render_document(document: Document) -> str:
    """Write a document in the on-disk format.

    Fields keep their order, text is not escaped to ASCII, and the body is
    written exactly as given after one blank separator line. A document with no
    fields gets an empty block, not ``{}``.

    Args:
        document: The fields and body to write.

    Returns:
        The file text, with LF newlines and no BOM.
    """
    fields = (
        yaml.safe_dump(
            dict(document.meta),
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
            width=YAML_WIDTH,
        )
        if document.meta
        else ""
    )
    return f"{DELIMITER}\n{fields}{DELIMITER}\n\n{normalize_newlines(document.body)}"
