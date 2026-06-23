"""Turning the target of an upgrade or a downgrade into a version."""

from collections.abc import Mapping

from promptverse.activation import Command, Move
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


def resolve_diff_pair(
    graph: Graph,
    tags: Mapping[str, str],
    active: str | None,
    from_token: str | None,
    to_token: str | None,
) -> tuple[str, str]:
    """Choose the two versions that ``prompt diff`` compares.

    ``--to`` defaults to the active version, and ``--from`` defaults to the parent of
    ``--to``.

    Args:
        graph: The versions of the prompt.
        tags: Tag names mapped to version IDs.
        active: The active version ID, or None.
        from_token: The ``--from`` value, or None.
        to_token: The ``--to`` value, or None.

    Returns:
        The IDs to compare, older side first.

    Raises:
        PromptverseError: With ``E_NO_ACTIVE`` if ``--to`` is missing and nothing is
            active, ``E_NO_PARENT`` if ``--to`` is a root and ``--from`` is missing,
            ``E_PARENT_MISSING`` if its parent does not exist, or the resolution
            errors for a target that matches nothing.
    """
    if to_token is not None:
        new = resolve_target(graph, tags, to_token)
    elif active is not None and active in graph.versions:
        new = active
    else:
        raise PromptverseError(
            ErrorCode.NO_ACTIVE,
            "nothing is active, so there is no version to compare",
            ["pass --to VERSION"],
        )
    if from_token is not None:
        return resolve_target(graph, tags, from_token), new
    parent = graph.versions[new].parent
    if parent is None:
        raise PromptverseError(
            ErrorCode.NO_PARENT,
            f"{new} is the root, so it has no parent to compare with",
            ["pass --from VERSION"],
        )
    if parent not in graph.versions:
        raise PromptverseError(
            ErrorCode.PARENT_MISSING,
            f"the parent {parent} of {new} does not exist",
            ["pass --from VERSION", "or run: prompt validate"],
        )
    return parent, new
