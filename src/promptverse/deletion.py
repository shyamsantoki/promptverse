"""Planning the deletion of one version, or of a version and everything below it."""

from dataclasses import replace

from promptverse.changelog import update_changelog
from promptverse.errors import ErrorCode, PromptverseError, WarningCode, format_warning
from promptverse.frontmatter import render_document
from promptverse.graph import (
    Graph,
    ancestors,
    build_graph,
    children,
    descendants,
    describe_version,
)
from promptverse.model import ROOT_TYPE, Version, version_to_document
from promptverse.plan import Change, DeleteFile, Operation, Plan, WriteFile
from promptverse.pointers import render_active, render_tags
from promptverse.store import (
    ACTIVE_FILE,
    PROMPT_FILE,
    TAGS_FILE,
    VERSION_SUFFIX,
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

    Seals stay valid, because neither the parent nor the type is part of the hash.
    The only child of a deleted root becomes the new root, so it is given the
    ``initial`` type that every root has.

    Args:
        survivors: The versions that remain. Updated in place.
        graph: The versions before the deletion.
        target: The version being deleted.

    Returns:
        The notes that describe each change, in child ID order.
    """
    notes = []
    for kid in children(graph, target.id):
        old_type = survivors[kid].type
        new_type = old_type if target.parent else ROOT_TYPE
        survivors[kid] = replace(survivors[kid], parent=target.parent, type=new_type)
        notes.append(f"parent of {kid}: {target.id} -> {target.parent or ROOT_TEXT}")
        if new_type != old_type:
            notes.append(f"type of {kid}: {old_type} -> {new_type}")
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


def _active_change(
    state: PromptState, graph: Graph, gone: set[str], operations: list[Operation]
) -> list[str]:
    """Plan moving VERSION off a deleted version.

    Args:
        state: The prompt as read from disk.
        graph: The versions before the deletion.
        gone: The IDs being deleted.
        operations: The plan so far. The VERSION write is added to it.

    Returns:
        A note describing the move, or nothing when the active version stays.
    """
    if state.active is None or state.active not in gone:
        return []
    new_active = surviving_active(state, graph, state.active, gone)
    operations.append(
        WriteFile(state.path / ACTIVE_FILE, render_active(new_active), is_new=False)
    )
    return [f"VERSION: {state.active} -> {new_active or 'none'}"]


def _changelog_change(
    state: PromptState, survivors: dict[str, Version], operations: list[Operation]
) -> tuple[str, ...]:
    """Plan regenerating the changelog from the versions that remain.

    Args:
        state: The prompt as read from disk.
        survivors: The versions that remain, with their new parents.
        operations: The plan so far. The PROMPT.md write is added to it.

    Returns:
        A warning when the markers are missing, otherwise nothing.
    """
    if state.prompt_md is None:
        return ()
    updated = update_changelog(state.prompt_md, survivors.values(), PROMPT_FILE)
    if updated is None:
        return (
            format_warning(
                WarningCode.CHANGELOG_MARKERS,
                "PROMPT.md has no changelog markers, so the changelog is stale",
            ),
        )
    operations.append(WriteFile(state.path / PROMPT_FILE, updated, is_new=False))
    return ()


def plan_delete(state: PromptState, target_id: str, *, cascade: bool) -> Change:
    """Plan deleting a version, with everything that has to follow.

    Without ``cascade`` the children of the deleted version are given its parent,
    and the only child of a deleted root becomes the root. With ``cascade`` the whole
    subtree goes and nothing is reparented. In the same plan, ``VERSION`` moves off a
    deleted version, tags that pointed at deleted versions are removed, and the
    changelog is regenerated.

    Args:
        state: The prompt as read from disk. It must have loaded cleanly.
        target_id: The version to delete. It must exist.
        cascade: Whether to delete the descendants as well.

    Returns:
        The plan, whose notes list every side effect, and a summary line.

    Raises:
        PromptverseError: With ``E_LAST_VERSION``, ``E_ROOT_CASCADE`` or
            ``E_ROOT_HAS_BRANCHES`` when the deletion is not allowed.
    """
    graph = build_graph(state.versions.values())
    check_deletable(graph, target_id, cascade)
    gone = set(deleted_ids(graph, target_id, cascade))
    survivors = {vid: v for vid, v in state.versions.items() if vid not in gone}
    reparent_notes = (
        [] if cascade else _reparent(survivors, graph, state.versions[target_id])
    )
    reparented = [
        vid for vid in sorted(survivors) if survivors[vid] != state.versions[vid]
    ]
    operations: list[Operation] = [
        DeleteFile(state.path / f"{vid}{VERSION_SUFFIX}") for vid in sorted(gone)
    ]
    operations += [
        WriteFile(
            state.path / f"{vid}{VERSION_SUFFIX}",
            render_document(version_to_document(survivors[vid])),
            is_new=False,
        )
        for vid in reparented
    ]
    notes = list(reparent_notes)
    notes += _tag_changes(state, gone, operations)
    notes += _active_change(state, graph, gone, operations)
    warnings = _changelog_change(state, survivors, operations)
    summary = (
        f"deleted {target_id}" if len(gone) == 1 else f"deleted {len(gone)} versions"
    )
    return Change(Plan(tuple(operations), tuple(notes)), summary, True, warnings)
