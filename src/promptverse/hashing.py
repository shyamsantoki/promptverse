"""The canonical hash that seals a version."""


def normalize_newlines(text: str) -> str:
    """Convert CRLF and lone CR line endings to LF.

    Args:
        text: Text read from a file, possibly with Windows or old Mac newlines.

    Returns:
        The text with only LF line endings.
    """
    return text.replace("\r\n", "\n").replace("\r", "\n")
