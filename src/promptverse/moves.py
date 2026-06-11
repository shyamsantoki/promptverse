"""Turning the target of an upgrade or a downgrade into a version."""

from collections.abc import Mapping
from dataclasses import dataclass

from promptverse.activation import Command
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import (
    Graph,
    ancestors,
    describe_version,
    follow_children,
    follow_parents,
    heads,
    reachable_heads,
)
from promptverse.resolve import (
    RelativeKind,
    RelativeTarget,
    parse_relative,
    resolve_target,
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


def _relative_move(
    graph: Graph, active: str | None, token: str, target: RelativeTarget
) -> Move:
    """Resolve ``head``, ``base``, ``+N`` or ``-N``.

    Args:
        graph: The versions of the prompt.
        active: The active version ID, or None.
        token: What the user typed, for messages.
        target: The parsed relative target.

    Returns:
        The version it points at.

    Raises:
        PromptverseError: If nothing is active for a form that needs it, or the move
            runs out of tree.
    """
    if target.kind is RelativeKind.HEAD:
        return _head_move(graph, active)
    if active is None:
        raise _needs_active(token)
    if target.kind is RelativeKind.FORWARD:
        return Move(follow_children(graph, active, target.steps))
    if target.kind is RelativeKind.BACK:
        return Move(follow_parents(graph, active, target.steps))
    above = ancestors(graph, active)
    if not above:
        raise PromptverseError(ErrorCode.AT_ROOT, "already at root")
    return Move(above[-1])


def resolve_move(
    graph: Graph,
    tags: Mapping[str, str],
    active: str | None,
    token: str | None,
    command: Command,
) -> Move:
    """Find the version an upgrade or a downgrade should activate.

    ``upgrade`` understands ``head`` and ``+N`` and defaults to ``head``.
    ``downgrade`` understands ``base`` and ``-N`` and defaults to ``-1``. Any
    command also takes an ID, a tag or a unique ID prefix.

    Args:
        graph: The versions of the prompt.
        tags: Tag names mapped to version IDs.
        active: The active version ID, or None.
        token: The target the user typed, or None for the command's default.
        command: The command that was run.

    Returns:
        The version to activate.

    Raises:
        PromptverseError: With ``E_ACTIVE_MISSING`` if VERSION names no version, or
            the error of whichever form could not be resolved.
    """
    if active is not None and active not in graph.versions:
        raise PromptverseError(
            ErrorCode.ACTIVE_MISSING,
            f"VERSION names {active}, which does not exist",
            ["run: prompt validate"],
        )
    text = token if token is not None else DEFAULT_TARGETS[command]
    relative = parse_relative(text, FORMS[command])
    if relative is not None:
        return _relative_move(graph, active, text, relative)
    return Move(resolve_target(graph, tags, text))
