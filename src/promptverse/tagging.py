"""Planning changes to the TAGS file."""

from collections.abc import Mapping

from promptverse.activation import Activation
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import build_graph
from promptverse.plan import DeleteFile, Plan, WriteFile
from promptverse.pointers import render_tags
from promptverse.resolve import resolve_target, validate_tag_name
from promptverse.store import TAGS_FILE, PromptState


def _write_tags(state: PromptState, tags: Mapping[str, str]) -> Plan:
    """Plan the TAGS file for a set of tags.

    Args:
        state: The prompt as read from disk.
        tags: The tags the file should hold. Empty means the file is deleted.

    Returns:
        A plan that writes the sorted file, or deletes it when no tags are left.
    """
    path = state.path / TAGS_FILE
    if not tags:
        return Plan(operations=(DeleteFile(path),))
    return Plan(operations=(WriteFile(path, render_tags(tags), is_new=not state.tags),))


def plan_tag_set(state: PromptState, tag: str, target: str) -> Activation:
    """Plan pointing a tag at a version, creating or moving it.

    A draft may be tagged, and ``validate`` warns about it.

    Args:
        state: The prompt as read from disk. It must have loaded cleanly.
        tag: The tag name.
        target: The ID of the version to tag. It must exist.

    Returns:
        The plan and the line to print. A tag that already points there changes
        nothing, and one that points elsewhere is moved.

    Raises:
        PromptverseError: With ``E_TAGS_FORMAT`` for an invalid or reserved name.
    """
    validate_tag_name(tag)
    previous = state.tags.get(tag)
    if previous == target:
        return Activation(Plan(), f"{tag} already points at {target}", False)
    summary = (
        f"tagged {tag}: {target}"
        if previous is None
        else f"moved {tag}: {previous} -> {target}"
    )
    return Activation(_write_tags(state, {**state.tags, tag: target}), summary, True)


def plan_tag_rm(state: PromptState, tag: str) -> Activation:
    """Plan removing a tag.

    Args:
        state: The prompt as read from disk. It must have loaded cleanly.
        tag: The tag name.

    Returns:
        The plan and the line to print. Removing the last tag deletes the file.

    Raises:
        PromptverseError: With ``E_TAG_NOT_FOUND`` if there is no such tag.
    """
    if tag not in state.tags:
        known = ", ".join(sorted(state.tags)) or "none"
        raise PromptverseError(
            ErrorCode.TAG_NOT_FOUND,
            f"no tag named '{tag}'",
            [f"tags: {known}"],
        )
    remaining = {name: target for name, target in state.tags.items() if name != tag}
    summary = f"removed tag {tag} (was {state.tags[tag]})"
    return Activation(_write_tags(state, remaining), summary, True)


def select_tag_target(state: PromptState, token: str | None) -> str:
    """Pick the version a tag should point at.

    Args:
        state: The prompt as read from disk.
        token: The ``--version`` value, or None to use the active version.

    Returns:
        The version ID.

    Raises:
        PromptverseError: With ``E_NO_ACTIVE`` when nothing is active and no version
            was given, ``E_ACTIVE_MISSING`` when VERSION names no version, or the
            resolution errors for a token that matches nothing.
    """
    if token is not None:
        return resolve_target(build_graph(state.versions.values()), state.tags, token)
    if state.active is None:
        raise PromptverseError(
            ErrorCode.NO_ACTIVE,
            "nothing is active, so there is no version to tag by default",
            ["pass --version TARGET"],
        )
    if state.active not in state.versions:
        raise PromptverseError(
            ErrorCode.ACTIVE_MISSING,
            f"VERSION names {state.active}, which does not exist",
            ["run: prompt validate"],
        )
    return state.active
