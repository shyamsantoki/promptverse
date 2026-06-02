"""Finding the ${name} placeholders in a prompt body."""

import re

# "$$" is tried first at each position, so it is consumed as a pair and the
# text after it is literal. That makes "$${x}" plain text, scanned left to right.
PLACEHOLDER_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
PLACEHOLDER_PATTERN = re.compile(rf"\$\$|\$\{{({PLACEHOLDER_NAME.pattern})\}}")


def find_placeholders(body: str) -> list[str]:
    """List the variables a prompt body expects, in order of first use.

    A placeholder is a name in braces after a dollar sign. The name is letters,
    digits and underscores and does not start with a digit. A doubled dollar sign
    is an escaped dollar, and a bare dollar name or a name with spaces inside the
    braces is just text.

    Args:
        body: The prompt text.

    Returns:
        Each distinct placeholder name once, in the order it first appears.
    """
    names = (match[1] for match in PLACEHOLDER_PATTERN.finditer(body) if match[1])
    return list(dict.fromkeys(names))
