"""Pure functions over the tree of versions that makes up one prompt."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.model import Version


@dataclass(frozen=True)
class Graph:
    """The versions of one prompt and the child links between them.

    Build it with ``build_graph``. Child lists are sorted by version ID, which is
    chronological order, so every result derived from them is deterministic.

    Attributes:
        versions: Every version, by ID.
        child_ids: For every ID, the IDs of its children in ascending order.
    """

    versions: Mapping[str, Version]
    child_ids: Mapping[str, tuple[str, ...]]


def build_graph(versions: Iterable[Version]) -> Graph:
    """Index versions by ID and link each one to its children.

    A version whose parent does not exist is kept but linked to nothing, so
    ``validate`` can still report it instead of this function failing.

    Args:
        versions: The versions of one prompt.

    Returns:
        The graph.
    """
    by_id = {version.id: version for version in versions}
    grouped: dict[str, list[str]] = {version_id: [] for version_id in by_id}
    for version in by_id.values():
        if version.parent is not None and version.parent in grouped:
            grouped[version.parent].append(version.id)
    return Graph(
        versions=by_id,
        child_ids={
            version_id: tuple(sorted(ids)) for version_id, ids in grouped.items()
        },
    )


def roots(graph: Graph) -> list[str]:
    """List the versions that have no parent.

    Args:
        graph: The graph to search.

    Returns:
        The IDs in ascending order. A valid prompt has exactly one.
    """
    return sorted(version.id for version in graph.versions.values() if version.is_root)


def children(graph: Graph, version_id: str) -> tuple[str, ...]:
    """List the direct children of a version.

    Args:
        graph: The graph to search.
        version_id: An ID that exists in the graph.

    Returns:
        The child IDs in ascending order.

    Raises:
        KeyError: If the ID is not in the graph.
    """
    return graph.child_ids[version_id]


def heads(graph: Graph) -> list[str]:
    """List the tips of every branch: versions with no children.

    Args:
        graph: The graph to search.

    Returns:
        The IDs in ascending order.
    """
    return sorted(
        version_id for version_id, kids in graph.child_ids.items() if not kids
    )


def ancestors(graph: Graph, version_id: str) -> list[str]:
    """List the versions a version was derived from, nearest first.

    The walk stops at a missing parent or at a version it has already seen, so a
    damaged prompt with a cycle cannot make it loop forever.

    Args:
        graph: The graph to search.
        version_id: An ID that exists in the graph.

    Returns:
        The parent, then its parent, and so on, ending at the root. Empty for a root.

    Raises:
        KeyError: If the ID is not in the graph.
    """
    found: list[str] = []
    seen = {version_id}
    parent = graph.versions[version_id].parent
    while parent is not None and parent in graph.versions and parent not in seen:
        found.append(parent)
        seen.add(parent)
        parent = graph.versions[parent].parent
    return found


def descendants(graph: Graph, version_id: str) -> list[str]:
    """List every version derived from a version, directly or not.

    Args:
        graph: The graph to search.
        version_id: An ID that exists in the graph.

    Returns:
        The IDs in ascending order, not including the version itself.

    Raises:
        KeyError: If the ID is not in the graph.
    """
    seen = {version_id}
    pending = list(graph.child_ids[version_id])
    while pending:
        current = pending.pop()
        if current not in seen:
            seen.add(current)
            pending.extend(graph.child_ids[current])
    return sorted(seen - {version_id})


def reachable_heads(graph: Graph, version_id: str) -> list[str]:
    """List the branch tips that a version leads to.

    Args:
        graph: The graph to search.
        version_id: An ID that exists in the graph.

    Returns:
        The heads among its descendants in ascending order, or the version itself
        when it is a head.

    Raises:
        KeyError: If the ID is not in the graph.
    """
    if not graph.child_ids[version_id]:
        return [version_id]
    return [
        found for found in descendants(graph, version_id) if not graph.child_ids[found]
    ]


def is_strict_ancestor(graph: Graph, ancestor_id: str, version_id: str) -> bool:
    """Tell whether one version lies above another in the tree.

    Args:
        graph: The graph to search.
        ancestor_id: The candidate ancestor.
        version_id: The version whose ancestry is checked. It must exist.

    Returns:
        True if ``ancestor_id`` is a parent, grandparent and so on. A version is
        not its own ancestor.

    Raises:
        KeyError: If ``version_id`` is not in the graph.
    """
    return ancestor_id in ancestors(graph, version_id)


def lowest_common_ancestor(graph: Graph, first_id: str, second_id: str) -> str | None:
    """Find the nearest version that both versions descend from.

    A version counts as its own ancestor here, so the result is one of the two
    when one lies above the other.

    Args:
        graph: The graph to search.
        first_id: An ID that exists in the graph.
        second_id: An ID that exists in the graph.

    Returns:
        The common version closest to ``first_id``, or None if they share none.

    Raises:
        KeyError: If either ID is not in the graph.
    """
    second_line = {second_id, *ancestors(graph, second_id)}
    for candidate in (first_id, *ancestors(graph, first_id)):
        if candidate in second_line:
            return candidate
    return None


def describe_version(graph: Graph, version_id: str) -> str:
    """Format a version as ``id [type] message`` for error hints.

    Args:
        graph: The graph holding the version.
        version_id: An ID that exists in the graph.

    Returns:
        The one line description.
    """
    version = graph.versions[version_id]
    return f"{version_id} [{version.type}] {version.message}"


def follow_children(graph: Graph, start_id: str, steps: int) -> str:
    """Move down the tree by following one child link per step.

    This is the ``+N`` move of ``upgrade``. Each step needs exactly one child,
    because choosing between branches is never guessed.

    Args:
        graph: The graph to walk.
        start_id: An ID that exists in the graph.
        steps: How many links to follow, at least 1.

    Returns:
        The ID reached after the given number of steps.

    Raises:
        ValueError: If ``steps`` is less than 1.
        PromptverseError: With ``E_NO_CHILD`` if a version on the way is a head, or
            ``E_MULTIPLE_CHILDREN`` (listing them) if it has several children.
    """
    if steps < 1:
        raise ValueError("steps must be at least 1")
    current = start_id
    for _ in range(steps):
        kids = graph.child_ids[current]
        if not kids:
            raise PromptverseError(
                ErrorCode.NO_CHILD, f"already at head: {current} has no child"
            )
        if len(kids) > 1:
            raise PromptverseError(
                ErrorCode.MULTIPLE_CHILDREN,
                f"{current} has {len(kids)} children, so the next step is ambiguous",
                [describe_version(graph, kid) for kid in kids],
            )
        current = kids[0]
    return current


def follow_parents(graph: Graph, start_id: str, steps: int) -> str:
    """Move up the tree by following one parent link per step.

    This is the ``-N`` move of ``downgrade``.

    Args:
        graph: The graph to walk.
        start_id: An ID that exists in the graph.
        steps: How many links to follow, at least 1.

    Returns:
        The ID reached after the given number of steps.

    Raises:
        ValueError: If ``steps`` is less than 1.
        PromptverseError: With ``E_AT_ROOT`` if the root is reached before the
            last step, or if the start is already the root.
    """
    if steps < 1:
        raise ValueError("steps must be at least 1")
    above = ancestors(graph, start_id)
    if steps > len(above):
        raise PromptverseError(ErrorCode.AT_ROOT, "already at root")
    return above[steps - 1]


def find_cycle(graph: Graph) -> list[str] | None:
    """Find versions whose parent links lead back to themselves.

    Every version is walked at most once, so the cost grows with the number of
    versions, not with how deep the chains are.

    Args:
        graph: The graph to check.

    Returns:
        The IDs on the first cycle found, in ascending order, or None when the
        parent links form a proper tree. Versions that only lead into a cycle are
        not part of it and are left out.
    """
    cleared: set[str] = set()
    for start in sorted(graph.versions):
        path: list[str] = []
        current: str | None = start
        while (
            current is not None and current in graph.versions and current not in cleared
        ):
            if current in path:
                return sorted(path[path.index(current) :])
            path.append(current)
            current = graph.versions[current].parent
        cleared.update(path)
    return None
