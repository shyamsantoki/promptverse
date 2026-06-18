"""Error codes and the exception type raised by promptverse."""

from collections.abc import Sequence
from enum import StrEnum


class ErrorCode(StrEnum):
    """Stable identifiers for every error the tool can report.

    The value is the text printed in ``error[CODE]`` and used in ``--json``
    output, so a member's value must never change once released.
    """

    NO_CONFIG = "E_NO_CONFIG"
    FORMAT_TOO_NEW = "E_FORMAT_TOO_NEW"
    DIR_OUTSIDE_PROJECT = "E_DIR_OUTSIDE_PROJECT"
    CONFIG_EXISTS = "E_CONFIG_EXISTS"

    FRONTMATTER = "E_FRONTMATTER"
    PROMPT_MD_MISSING = "E_PROMPT_MD_MISSING"
    FIELD = "E_FIELD"
    CONFIG_VALUE = "E_CONFIG_VALUE"
    BAD_VERSION_ID = "E_BAD_VERSION_ID"
    SEAL_PARTIAL = "E_SEAL_PARTIAL"
    SEAL_MISMATCH = "E_SEAL_MISMATCH"

    BAD_NAME = "E_BAD_NAME"
    PROMPT_NOT_FOUND = "E_PROMPT_NOT_FOUND"
    PROMPT_EXISTS = "E_PROMPT_EXISTS"
    NAME_REQUIRED = "E_NAME_REQUIRED"
    AMBIGUOUS_TARGET = "E_AMBIGUOUS_TARGET"
    VERSION_NOT_FOUND = "E_VERSION_NOT_FOUND"
    TAG_NOT_FOUND = "E_TAG_NOT_FOUND"
    TAGS_FORMAT = "E_TAGS_FORMAT"
    TAG_MISSING = "E_TAG_MISSING"

    MISSING_OPTION = "E_MISSING_OPTION"
    CONFIRMATION_REQUIRED = "E_CONFIRMATION_REQUIRED"
    BAD_MESSAGE = "E_BAD_MESSAGE"
    BAD_TYPE = "E_BAD_TYPE"

    UNEDITED_TEMPLATE = "E_UNEDITED_TEMPLATE"
    EMPTY_BODY = "E_EMPTY_BODY"
    UNEDITED_COPY = "E_UNEDITED_COPY"
    NO_ACTIVE = "E_NO_ACTIVE"
    NO_PARENT = "E_NO_PARENT"
    LAST_VERSION = "E_LAST_VERSION"
    ROOT_HAS_BRANCHES = "E_ROOT_HAS_BRANCHES"
    ROOT_CASCADE = "E_ROOT_CASCADE"

    WRONG_DIRECTION = "E_WRONG_DIRECTION"
    NOT_RELATED = "E_NOT_RELATED"
    MULTIPLE_HEADS = "E_MULTIPLE_HEADS"
    NO_CHILD = "E_NO_CHILD"
    MULTIPLE_CHILDREN = "E_MULTIPLE_CHILDREN"
    AT_ROOT = "E_AT_ROOT"

    ROOT_COUNT = "E_ROOT_COUNT"
    PARENT_MISSING = "E_PARENT_MISSING"
    CYCLE = "E_CYCLE"
    ACTIVE_MISSING = "E_ACTIVE_MISSING"
    ACTIVE_UNSEALED = "E_ACTIVE_UNSEALED"

    WRITE_FAILED = "E_WRITE_FAILED"
    PATH_ESCAPE = "E_PATH_ESCAPE"


class WarningCode(StrEnum):
    """Stable identifiers for the warnings ``validate`` can report.

    A warning does not fail a command. ``validate --strict`` treats it as an error.
    """

    NO_ACTIVE = "W_NO_ACTIVE"
    UNEDITED_COPY = "W_UNEDITED_COPY"
    ID_ORDER = "W_ID_ORDER"
    UNDECLARED_INPUT = "W_UNDECLARED_INPUT"
    UNUSED_INPUT = "W_UNUSED_INPUT"
    CHANGELOG_MARKERS = "W_CHANGELOG_MARKERS"
    CHANGELOG_STALE = "W_CHANGELOG_STALE"
    TAG_DRAFT = "W_TAG_DRAFT"
    UNKNOWN_KEY = "W_UNKNOWN_KEY"
    STRAY_FILE = "W_STRAY_FILE"
    STALE_TEMP = "W_STALE_TEMP"


class PromptverseError(Exception):
    """A domain error with a stable code, a message and optional hints.

    Commands raise it. The CLI layer prints it and chooses the exit code, so
    core modules never print or exit on their own.

    Attributes:
        code: The stable identifier shown as ``error[CODE]``.
        message: A one line description of what went wrong.
        hints: Suggestions for fixing it, in the order they should be shown.
    """

    def __init__(
        self, code: ErrorCode, message: str, hints: Sequence[str] = ()
    ) -> None:
        """Store the code, message and hints.

        Args:
            code: The error code.
            message: A one line description of the failure.
            hints: Zero or more suggestions for the user.
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.hints = tuple(hints)

    def render(self) -> str:
        """Format the error the way it is written to stderr.

        Returns:
            ``error[CODE]: message`` followed by one indented ``hint:`` line
            for each hint.
        """
        lines = [f"error[{self.code}]: {self.message}"]
        lines.extend(f"  hint: {hint}" for hint in self.hints)
        return "\n".join(lines)


def format_warning(code: WarningCode, message: str) -> str:
    """Write a warning the way commands print it to stderr.

    Args:
        code: The warning code.
        message: What is wrong.

    Returns:
        ``warning[CODE]: message``, the counterpart of ``PromptverseError.render``.
    """
    return f"warning[{code}]: {message}"
