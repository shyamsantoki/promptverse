"""Names, tags and version targets: checking them and finding what they point at."""

import re

from promptverse.errors import ErrorCode, PromptverseError

# fullmatch is used everywhere because "$" also matches before a trailing newline.
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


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
