"""Names, tags and version targets: checking them and finding what they point at."""

import re

from promptverse.errors import ErrorCode, PromptverseError

# fullmatch is used everywhere because "$" also matches before a trailing newline.
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

# Tags start with a letter and IDs with a digit, so the two can never be confused.
TAG_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,31}")

# Words that mean something as a target, so a tag may not use them.
RESERVED_TAGS = frozenset({"head", "base", "current", "latest", "root"})


def validate_name(name: str) -> str:
    """Check a prompt name before any path is built from it.

    The pattern rules out dots, slashes and upper case, so ``..`` and path
    separators can never reach the filesystem.

    Args:
        name: The candidate prompt name.

    Returns:
        The name, unchanged.

    Raises:
        PromptverseError: With ``E_BAD_NAME`` if it does not match the pattern.
    """
    if not NAME_PATTERN.fullmatch(name):
        raise PromptverseError(
            ErrorCode.BAD_NAME,
            f"'{name}' is not a valid prompt name",
            [
                "use 1 to 64 lower case letters, digits, _ or -, "
                "starting with a letter or digit"
            ],
        )
    return name


def validate_tag_name(tag: str) -> str:
    """Check a tag name.

    Args:
        tag: The candidate tag name.

    Returns:
        The tag, unchanged.

    Raises:
        PromptverseError: With ``E_TAGS_FORMAT`` if it does not match the pattern
            or is a reserved word.
    """
    if not TAG_PATTERN.fullmatch(tag):
        raise PromptverseError(
            ErrorCode.TAGS_FORMAT,
            f"'{tag}' is not a valid tag name",
            ["use 1 to 32 lower case letters, digits, _ or -, starting with a letter"],
        )
    if tag in RESERVED_TAGS:
        raise PromptverseError(
            ErrorCode.TAGS_FORMAT,
            f"'{tag}' is reserved and cannot be used as a tag",
            [f"reserved words: {', '.join(sorted(RESERVED_TAGS))}"],
        )
    return tag
