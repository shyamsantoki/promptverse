"""Laying out the version graph as rails, the way ``git log --graph`` draws it."""

from promptverse.graph import Graph, children


def _reachable(graph: Graph) -> set[str]:
    """Collect the versions that can be reached walking down from a top.

    A top is a root, or a version whose parent does not exist. Versions that only
    form a parent cycle have no way in and are left out, which ``validate``
    reports. The walk is iterative, so a long chain cannot hit the recursion limit.

    Args:
        graph: The versions of one prompt.

    Returns:
        The IDs of every version that is part of the drawing.
    """
    known = graph.versions
    pending = [
        v.id for v in known.values() if v.parent is None or v.parent not in known
    ]
    seen: set[str] = set()
    while pending:
        version_id = pending.pop()
        if version_id not in seen:
            seen.add(version_id)
            pending.extend(children(graph, version_id))
    return seen


def newest_first(graph: Graph) -> list[str]:
    """List the versions newest first, with every version before its parent.

    The newest ID goes first among the versions that are ready, meaning all of
    their children are already listed. That is plain descending ID order unless a
    clock was wrong and a child has an older ID than its parent.

    Args:
        graph: The versions of one prompt.

    Returns:
        The IDs of the drawn versions, children always before their parents.
    """
    drawn = _reachable(graph)
    waiting = {version_id: len(children(graph, version_id)) for version_id in drawn}
    ready = [version_id for version_id, count in waiting.items() if count == 0]
    order: list[str] = []
    while ready:
        # A heap would be faster, but ready stays small: it holds only the tips.
        newest = max(ready)
        ready.remove(newest)
        order.append(newest)
        parent = graph.versions[newest].parent
        if parent is not None and parent in waiting:
            waiting[parent] -= 1
            if waiting[parent] == 0:
                ready.append(parent)
    return order
