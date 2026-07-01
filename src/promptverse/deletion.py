"""Planning the deletion of one version, or of a version and everything below it."""

from dataclasses import replace

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import (
    Graph,
    ancestors,
    children,
    descendants,
    describe_version,
)
from promptverse.model import Version
from promptverse.plan import DeleteFile, Operation, WriteFile
from promptverse.pointers import render_tags
from promptverse.store import (
    TAGS_FILE,
    PromptState,
)

ROOT_TEXT = "ROOT"
DESTROY_HINT = "to remove the whole prompt, use: prompt destroy --name NAME"


def check_deletable(graph: Graph, target: str, cascade: bool) -> None:
    """Refuse the deletions the spec does not allow.

    The rules are checked in this order. The only version of a prompt cannot go, a
    root cannot be deleted with ``--cascade`` because that is ``destroy``, and a root
    with several children would leave several roots.

    Args:
        graph: The versions of the prompt.
        target: The version to delete. It must exist.
        cascade: Whether the descendants are deleted too.

    Raises:
        PromptverseError: With ``E_LAST_VERSION``, ``E_ROOT_CASCADE`` or
            ``E_ROOT_HAS_BRANCHES``.
    """
    if len(graph.versions) == 1:
        raise PromptverseError(
            ErrorCode.LAST_VERSION,
            "this is the only version of the prompt",
            [DESTROY_HINT],
        )
    if graph.versions[target].parent is not None:
        return
    if cascade:
        raise PromptverseError(
            ErrorCode.ROOT_CASCADE,
            "deleting the root with --cascade would delete every version",
            [DESTROY_HINT],
        )
    kids = children(graph, target)
    if len(kids) > 1:
        raise PromptverseError(
            ErrorCode.ROOT_HAS_BRANCHES,
            f"the root has {len(kids)} children, so it would leave several roots",
            [describe_version(graph, kid) for kid in kids],
        )


def deleted_ids(graph: Graph, target: str, cascade: bool) -> list[str]:
    """List the versions a deletion removes.

    Args:
        graph: The versions of the prompt.
        target: The version to delete.
        cascade: Whether the descendants go too.

    Returns:
        The target alone, or the target and all its descendants, in ID order.
    """
    return sorted([target, *descendants(graph, target)] if cascade else [target])


def surviving_active(
    state: PromptState, graph: Graph, active: str, gone: set[str]
) -> str | None:
    """Find what VERSION should hold after a deletion.

    Args:
        state: The prompt as read from disk.
        graph: The versions of the prompt before the deletion.
        active: The active version, which is being deleted.
        gone: The IDs being deleted.

    Returns:
        The nearest ancestor of the active version that survives and is sealed, or
        None when there is none.
    """
    for candidate in ancestors(graph, active):
        if candidate not in gone and state.versions[candidate].is_sealed:
            return candidate
    return None


def _reparent(
    survivors: dict[str, Version], graph: Graph, target: Version
) -> list[str]:
    """Point the children of a deleted version at its parent.

    Seals stay valid, because the parent is not part of the hash.

    Args:
        survivors: The versions that remain. Updated in place.
        graph: The versions before the deletion.
        target: The version being deleted.

    Returns:
        The notes that describe each change, in child ID order.
    """
    notes = []
    for kid in children(graph, target.id):
        survivors[kid] = replace(survivors[kid], parent=target.parent)
        notes.append(f"parent of {kid}: {target.id} -> {target.parent or ROOT_TEXT}")
    return notes


def _tag_changes(
    state: PromptState, gone: set[str], operations: list[Operation]
) -> list[str]:
    """Plan removing the tags that point at deleted versions.

    Args:
        state: The prompt as read from disk.
        gone: The IDs being deleted.
        operations: The plan so far. The TAGS change is added to it.

    Returns:
        One note per removed tag, in tag order.
    """
    removed = sorted((tag, vid) for tag, vid in state.tags.items() if vid in gone)
    if not removed:
        return []
    kept = {tag: vid for tag, vid in state.tags.items() if vid not in gone}
    path = state.path / TAGS_FILE
    operations.append(
        WriteFile(path, render_tags(kept), is_new=False) if kept else DeleteFile(path)
    )
    return [f"remove tag {tag} (was {vid})" for tag, vid in removed]
