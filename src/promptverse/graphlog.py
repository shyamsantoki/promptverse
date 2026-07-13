"""Laying out the version graph as rails, the way ``git log --graph`` draws it."""

from dataclasses import dataclass

from promptverse.graph import Graph, children

NODE = "*"
RAIL = "|"
MERGE = "/"
CROSS = "_"
GAP = " "


@dataclass(frozen=True)
class GraphRow:
    """One line of the drawing.

    Attributes:
        rails: The rails and the node of the line, such as ``| * |``. It has no
            trailing spaces and is not padded to a common width yet.
        version_id: The version the line is for, or None for a connector line
            that only joins two rails.
    """

    rails: str
    version_id: str | None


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


def node_line(rails: list[str | None], column: int) -> str:
    """Draw the line of one version: its node among the rails of other branches.

    Args:
        rails: What each column waits for. None marks a free column.
        column: The column the version sits in.

    Returns:
        A node in its column, a rail in every other busy column, spaces in free ones.
    """
    cells = [
        NODE if index == column else (RAIL if waiting is not None else GAP)
        for index, waiting in enumerate(rails)
    ]
    return " ".join(cells).rstrip()


def join_line(rails: list[str | None], keep: int, merging: int) -> str:
    """Draw the line where one rail joins the rail on its left.

    Columns sit on even positions of the line. The joining rail ends in a slash
    right before its own column, and an underscore run carries it under any rail
    it crosses, as ``git log --graph`` does.

    Args:
        rails: What each column waits for, before the join.
        keep: The column that goes on, the left one.
        merging: The column that ends here. It must be right of ``keep``.

    Returns:
        The line, with a rail in every busy column except the merging one.
    """
    cells = [GAP] * (2 * len(rails))
    for index, waiting in enumerate(rails):
        if waiting is not None and index != merging:
            cells[2 * index] = RAIL
    for position in range(2 * keep + 1, 2 * merging - 1):
        if cells[position] == GAP:
            cells[position] = CROSS
    cells[2 * merging - 1] = MERGE
    return "".join(cells).rstrip()
