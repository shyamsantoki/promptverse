"""Names, tags and version targets: checking them and finding what they point at."""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from enum import StrEnum

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import Graph, describe_version

# fullmatch is used everywhere because "$" also matches before a trailing newline.
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

# Tags start with a letter and IDs with a digit, so the two can never be confused.
TAG_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,31}")

# Words that mean something as a target, so a tag may not use them.
RESERVED_TAGS = frozenset({"head", "base", "current", "latest", "root"})

# N is a positive integer without leading zeros, and ASCII digits only.
STEP_PATTERN = re.compile(r"([+-])([1-9][0-9]*)")

VERSION_FILE_SUFFIX = ".md"
MAX_CANDIDATES = 10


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


def resolve_target(graph: Graph, tags: Mapping[str, str], token: str) -> str:
    """Find the version a plain target points at.

    The token is tried in this order, stopping at the first match: an exact
    version ID (a trailing ``.md`` is dropped first, so a pasted file name works),
    then a tag, then a unique prefix of one ID. The token is only ever compared
    with known IDs and tags, never joined into a path.

    Args:
        graph: The versions of the prompt.
        tags: Tag names mapped to version IDs.
        token: What the user typed.

    Returns:
        The ID of the version it names.

    Raises:
        PromptverseError: With ``E_TAG_MISSING`` if a tag points at a version that
            does not exist, ``E_AMBIGUOUS_TARGET`` if a prefix matches several
            versions, or ``E_VERSION_NOT_FOUND`` if nothing matches.
    """
    candidate = token.removesuffix(VERSION_FILE_SUFFIX)
    if candidate in graph.versions:
        return candidate
    if token in tags:
        return _tagged_version(graph, token, tags[token])
    matches = sorted(
        vid for vid in graph.versions if candidate and vid.startswith(candidate)
    )
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise _ambiguous(graph, token, matches)
    raise PromptverseError(
        ErrorCode.VERSION_NOT_FOUND,
        f"no version matches '{token}'",
        ["run 'prompt log' to see the versions and tags"],
    )


def _tagged_version(graph: Graph, tag: str, version_id: str) -> str:
    """Return the version a tag points at, which must exist.

    Args:
        graph: The versions of the prompt.
        tag: The tag name, used in the error message.
        version_id: The ID the tag points at.

    Returns:
        The same ID.

    Raises:
        PromptverseError: With ``E_TAG_MISSING`` if the version does not exist.
    """
    if version_id not in graph.versions:
        raise PromptverseError(
            ErrorCode.TAG_MISSING,
            f"tag '{tag}' points at {version_id}, which does not exist",
            [f"remove it with: prompt tag rm {tag}"],
        )
    return version_id


def _ambiguous(graph: Graph, token: str, matches: list[str]) -> PromptverseError:
    """Build the error for a prefix that matches several versions.

    Args:
        graph: The versions of the prompt.
        token: The prefix the user typed.
        matches: Every matching ID in ascending order, at least two.

    Returns:
        An ``E_AMBIGUOUS_TARGET`` error listing up to ten candidates.
    """
    hints = [describe_version(graph, vid) for vid in matches[:MAX_CANDIDATES]]
    if len(matches) > MAX_CANDIDATES:
        hints.append(f"and {len(matches) - MAX_CANDIDATES} more")
    return PromptverseError(
        ErrorCode.AMBIGUOUS_TARGET,
        f"'{token}' matches {len(matches)} versions",
        hints,
    )


class RelativeKind(StrEnum):
    """The kinds of relative target a command can accept."""

    HEAD = "head"
    BASE = "base"
    FORWARD = "+N"
    BACK = "-N"


@dataclass(frozen=True)
class RelativeTarget:
    """A target that is defined by position in the tree, not by name.

    Attributes:
        kind: Which relative form it is.
        steps: For ``FORWARD`` and ``BACK`` the N of ``+N`` and ``-N``, otherwise 1.
    """

    kind: RelativeKind
    steps: int = 1


def parse_relative(
    token: str, allowed: Collection[RelativeKind]
) -> RelativeTarget | None:
    """Recognize a relative token that the calling command accepts.

    A token that is relative in form but not allowed here returns None, so it is
    then resolved as a plain target and normally fails as not found.

    Args:
        token: What the user typed.
        allowed: The relative kinds this command accepts.

    Returns:
        The parsed target, or None if the token is not an allowed relative token.
    """
    for kind in (RelativeKind.HEAD, RelativeKind.BASE):
        if token == kind.value and kind in allowed:
            return RelativeTarget(kind)
    match = STEP_PATTERN.fullmatch(token)
    if match is None:
        return None
    kind = RelativeKind.FORWARD if match[1] == "+" else RelativeKind.BACK
    return RelativeTarget(kind, int(match[2])) if kind in allowed else None
