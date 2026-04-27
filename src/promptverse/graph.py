"""Pure functions over the tree of versions that makes up one prompt."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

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
