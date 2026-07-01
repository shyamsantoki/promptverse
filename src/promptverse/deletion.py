"""Planning the deletion of one version, or of a version and everything below it."""

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import (
    Graph,
    children,
    descendants,
    describe_version,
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
