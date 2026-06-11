"""Turning the target of an upgrade or a downgrade into a version."""

from dataclasses import dataclass

from promptverse.activation import Command
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import (
    Graph,
    describe_version,
    heads,
    reachable_heads,
)
from promptverse.resolve import (
    RelativeKind,
)

FORMS = {
    Command.UPGRADE: frozenset({RelativeKind.HEAD, RelativeKind.FORWARD}),
    Command.DOWNGRADE: frozenset({RelativeKind.BASE, RelativeKind.BACK}),
}
DEFAULT_TARGETS = {Command.UPGRADE: "head", Command.DOWNGRADE: "-1"}


@dataclass(frozen=True)
class Move:
    """The version a command is going to activate.

    Attributes:
        target: The version ID.
        note: A message to print when there is nothing to do, such as
            ``already at head``. None for a normal move.
    """

    target: str
    note: str | None = None


def _needs_active(token: str) -> PromptverseError:
    """Build the error for a relative target used with nothing active.

    Args:
        token: What the user typed.

    Returns:
        An ``E_NO_ACTIVE`` error ready to be raised.
    """
    return PromptverseError(
        ErrorCode.NO_ACTIVE,
        f"'{token}' is relative to the active version, and nothing is active",
        ["name a version instead, or run: prompt upgrade"],
    )


def _head_move(graph: Graph, active: str | None) -> Move:
    """Resolve ``head`` for an upgrade.

    Args:
        graph: The versions of the prompt.
        active: The active version ID, or None.

    Returns:
        The one head reachable from the active version, or from anywhere when
        nothing is active. If the active version is itself a head, the move is
        to it with the note ``already at head``.

    Raises:
        PromptverseError: With ``E_VERSION_NOT_FOUND`` if there are no versions or
            ``E_MULTIPLE_HEADS`` listing every candidate.
    """
    candidates = reachable_heads(graph, active) if active else heads(graph)
    if not candidates:
        raise PromptverseError(
            ErrorCode.VERSION_NOT_FOUND, "the prompt has no versions"
        )
    if active in candidates:
        others = [head for head in heads(graph) if head != active]
        extra = f", other heads: {', '.join(others)}" if others else ""
        return Move(active, f"already at head{extra}")
    if len(candidates) > 1:
        raise PromptverseError(
            ErrorCode.MULTIPLE_HEADS,
            f"{len(candidates)} heads can be reached, so 'head' is ambiguous",
            [describe_version(graph, head) for head in candidates],
        )
    return Move(candidates[0])
