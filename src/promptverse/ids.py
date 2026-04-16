"""Version IDs: validation, parsing, formatting and generation."""

import re
from collections.abc import Container, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from promptverse.errors import ErrorCode, PromptverseError

ID_FORMAT = "%Y%m%dT%H%M%SZ"

# [0-9] rather than \d, because \d also matches digits from other scripts.
ID_PATTERN = re.compile(r"[0-9]{8}T[0-9]{6}Z")

ID_EXAMPLE = "20251130T190234Z"

ONE_SECOND = timedelta(seconds=1)

FAKE_NOW_ENV = "PROMPTVERSE_FAKE_NOW"


def _bad_id(text: str) -> PromptverseError:
    """Build the error for a text that is not a version ID.

    Args:
        text: The rejected text.

    Returns:
        An ``E_BAD_VERSION_ID`` error ready to be raised.
    """
    return PromptverseError(
        ErrorCode.BAD_VERSION_ID,
        f"'{text}' is not a valid version ID",
        [f"IDs look like {ID_EXAMPLE} and must be a real UTC date and time"],
    )


def parse_id(text: str) -> datetime:
    """Parse a version ID into the UTC time it encodes.

    The pattern check comes first because ``strptime`` is lenient about digit
    counts, and a valid ID must have exactly the fixed width.

    Args:
        text: The candidate ID, for example ``20251130T190234Z``.

    Returns:
        A timezone-aware datetime in UTC.

    Raises:
        PromptverseError: If the text is not a real UTC date and time in the ID format.
    """
    if not ID_PATTERN.fullmatch(text):
        raise _bad_id(text)
    try:
        return datetime.strptime(text, ID_FORMAT).replace(tzinfo=UTC)
    except ValueError as err:
        raise _bad_id(text) from err


def is_valid_id(text: str) -> bool:
    """Tell whether text is a well-formed version ID.

    Args:
        text: The candidate ID.

    Returns:
        True if ``parse_id`` would accept it.
    """
    try:
        parse_id(text)
    except PromptverseError:
        return False
    return True


def format_id(moment: datetime) -> str:
    """Format a point in time as a version ID, in UTC, to whole seconds.

    Args:
        moment: A timezone-aware datetime. Sub-second parts are dropped.

    Returns:
        The ID, for example ``20251130T190234Z``.

    Raises:
        ValueError: If the datetime has no timezone, because guessing the
            local zone would produce a wrong ID on another machine.
    """
    if moment.tzinfo is None:
        raise ValueError("format_id needs a timezone-aware datetime")
    return moment.astimezone(UTC).strftime(ID_FORMAT)


def next_id(now: datetime, parent: str | None, taken: Container[str]) -> str:
    """Choose the ID for a new version.

    The ID is the current time to the second, pushed forward when needed so
    that it sorts after its parent (this guards against clock skew between
    machines) and does not collide with an existing version.

    Args:
        now: The current time, timezone-aware.
        parent: The parent version's ID, or None when creating a root.
        taken: The IDs already used in the prompt directory.

    Returns:
        A new, unused version ID.

    Raises:
        PromptverseError: If ``parent`` is not a valid version ID.
    """
    candidate = parse_id(format_id(now))
    if parent is not None:
        candidate = max(candidate, parse_id(parent) + ONE_SECOND)
    while format_id(candidate) in taken:
        candidate += ONE_SECOND
    return format_id(candidate)


class Clock(Protocol):
    """Source of the current time, injected so tests never patch globals."""

    def now(self) -> datetime:
        """Return the current time as a timezone-aware datetime."""
        ...


class SystemClock:
    """The real clock."""

    def now(self) -> datetime:
        """Return the current time in UTC.

        Returns:
            A timezone-aware datetime.
        """
        return datetime.now(UTC)


@dataclass(frozen=True)
class FixedClock:
    """A clock that always reports the same moment.

    Attributes:
        moment: The timezone-aware time to report.
    """

    moment: datetime

    def now(self) -> datetime:
        """Return the fixed moment.

        Returns:
            The moment given at construction.
        """
        return self.moment


def clock_from_env(environ: Mapping[str, str]) -> Clock:
    """Pick the clock for this run.

    ``PROMPTVERSE_FAKE_NOW`` is a test hook. When it holds a timestamp in ID
    format, every command sees that moment as the current time.

    Args:
        environ: The environment variables, normally ``os.environ``.

    Returns:
        A fixed clock when the hook is set and not empty, else the system clock.

    Raises:
        PromptverseError: If the hook is set to something that is not an ID.
    """
    fake_now = environ.get(FAKE_NOW_ENV)
    if not fake_now:
        return SystemClock()
    return FixedClock(parse_id(fake_now))
