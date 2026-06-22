"""Moving the VERSION pointer: direction rules, draft checks and sealing."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from promptverse.errors import ErrorCode, PromptverseError, WarningCode, format_warning
from promptverse.frontmatter import render_document
from promptverse.graph import (
    Graph,
    build_graph,
    describe_version,
    is_strict_ancestor,
    lowest_common_ancestor,
)
from promptverse.hashing import compute_hash, normalize_newlines
from promptverse.ids import format_id
from promptverse.model import Version, version_to_document
from promptverse.placeholders import find_placeholders
from promptverse.plan import Plan, WriteFile
from promptverse.pointers import render_active
from promptverse.promptdoc import PromptInput, parse_prompt_info
from promptverse.store import ACTIVE_FILE, PROMPT_FILE, VERSION_SUFFIX, PromptState
from promptverse.template import TEMPLATE_BODY


class Command(StrEnum):
    """The two commands that move the VERSION pointer."""

    UPGRADE = "upgrade"
    DOWNGRADE = "downgrade"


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


def _other(command: Command) -> Command:
    """Return the opposite command.

    Args:
        command: Either activation command.

    Returns:
        ``downgrade`` for ``upgrade`` and the reverse.
    """
    return Command.DOWNGRADE if command is Command.UPGRADE else Command.UPGRADE


def check_direction(
    graph: Graph, active: str | None, target: str, command: Command
) -> None:
    """Check that a move goes the way its command allows.

    ``upgrade`` may only go to a strict descendant of the active version, and
    ``downgrade`` only to a strict ancestor. A move to another branch takes two
    steps, so it is refused with the fork point to go back to first. Moving to the
    version that is already active is not checked here, the caller reports it.

    Args:
        graph: The versions of the prompt.
        active: The active version ID, or None.
        target: The version to activate.
        command: The command that was run.

    Raises:
        PromptverseError: With ``E_NO_ACTIVE`` for a downgrade with nothing active,
            ``E_WRONG_DIRECTION`` naming the other command, or ``E_NOT_RELATED``
            naming the common ancestor to go back to.
    """
    if active is None:
        if command is Command.DOWNGRADE:
            raise PromptverseError(
                ErrorCode.NO_ACTIVE,
                "nothing is active, so there is nothing to downgrade from",
                ["run: prompt upgrade"],
            )
        return
    if target == active:
        return
    below = is_strict_ancestor(graph, active, target)
    above = is_strict_ancestor(graph, target, active)
    if (command is Command.UPGRADE and below) or (
        command is Command.DOWNGRADE and above
    ):
        return
    if below or above:
        where = "below" if below else "above"
        raise PromptverseError(
            ErrorCode.WRONG_DIRECTION,
            f"{target} is {where} the active version, {command} cannot go there",
            [f"use: prompt {_other(command)} {target}"],
        )
    common = lowest_common_ancestor(graph, active, target)
    hint = (
        f"downgrade to {describe_version(graph, common)}, then go into the other branch"
        if common
        else "the two versions share no ancestor"
    )
    raise PromptverseError(
        ErrorCode.NOT_RELATED,
        f"{target} is on another branch than the active version {active}",
        [hint],
    )


def seal_version(version: Version, now: datetime) -> Version:
    """Lock a draft with its hash and the time it was sealed.

    Args:
        version: The draft to seal.
        now: The current time, timezone-aware.

    Returns:
        A copy with ``sha256`` and ``sealed_at`` set, and the body normalized the
        same way the hash sees it.
    """
    body = normalize_newlines(version.body)
    return replace(
        version,
        body=body,
        sha256=compute_hash(body, version.config),
        sealed_at=format_id(now),
    )


def verify_seal(version: Version) -> None:
    """Check that a sealed version still matches its hash.

    Args:
        version: The version to check. A draft passes, it has no seal to break.

    Raises:
        PromptverseError: With ``E_SEAL_MISMATCH`` if the body or config changed
            after sealing.
    """
    if version.sha256 is None:
        return
    if compute_hash(version.body, version.config) != version.sha256:
        raise PromptverseError(
            ErrorCode.SEAL_MISMATCH,
            f"{version.id} was edited after it was sealed",
            [
                "create a new version with: prompt update",
                "or repair the seal with: prompt seal --force",
            ],
        )


def check_draft(version: Version, parent: Version | None, force: bool) -> None:
    """Check that a draft is ready to become active.

    Args:
        version: The draft.
        parent: Its parent, or None for a root or when the parent is missing.
        force: Whether an unedited copy of the parent may pass. An empty body and
            the untouched template never can.

    Raises:
        PromptverseError: With ``E_EMPTY_BODY``, ``E_UNEDITED_TEMPLATE`` or
            ``E_UNEDITED_COPY``.
    """
    body = normalize_newlines(version.body)
    if not body.strip():
        raise PromptverseError(
            ErrorCode.EMPTY_BODY,
            f"{version.id} has an empty body",
            ["write the prompt text first"],
        )
    if body == TEMPLATE_BODY:
        raise PromptverseError(
            ErrorCode.UNEDITED_TEMPLATE,
            f"{version.id} still holds the template text",
            ["replace the TODO line with your prompt"],
        )
    if force or parent is None:
        return
    same_body = body == normalize_newlines(parent.body)
    if same_body and (version.config or {}) == (parent.config or {}):
        raise PromptverseError(
            ErrorCode.UNEDITED_COPY,
            f"{version.id} is identical to its parent {parent.id}",
            ["edit the body or config first", "or pass --force to activate it anyway"],
        )


@dataclass(frozen=True)
class Activation:
    """What an upgrade or a downgrade is going to do.

    Attributes:
        plan: The files to write. Empty when there is nothing to do.
        summary: The line to print, such as ``upgrade: none -> <id> (sealed)``, or
            ``already active``.
        changed: Whether anything will be written.
        warnings: Notes to print to stderr that do not stop the move.
    """

    plan: Plan
    summary: str
    changed: bool
    warnings: tuple[str, ...] = ()


def input_warnings(inputs: Sequence[PromptInput], body: str) -> tuple[str, ...]:
    """List placeholders in a body that are not declared as inputs.

    Nothing is reported when no inputs are declared, because there is nothing to
    compare against.

    Args:
        inputs: The inputs declared in PROMPT.md.
        body: The prompt text.

    Returns:
        One warning per undeclared placeholder, in order of first use.
    """
    if not inputs:
        return ()
    declared = {item.name for item in inputs}
    return tuple(
        format_warning(
            WarningCode.UNDECLARED_INPUT,
            f"the body uses the placeholder '{name}', which is not listed under inputs",
        )
        for name in find_placeholders(body)
        if name not in declared
    )


def _input_warnings(state: PromptState, version: Version) -> tuple[str, ...]:
    """List placeholders in a body that PROMPT.md does not declare as inputs.

    Nothing is reported when PROMPT.md is missing or unreadable, because a broken
    description must not stop an activation.

    Args:
        state: The prompt as read from disk.
        version: The version being activated.

    Returns:
        One warning per undeclared placeholder, in order of first use.
    """
    if state.prompt_md is None:
        return ()
    try:
        info = parse_prompt_info(state.prompt_md, PROMPT_FILE)
    except PromptverseError:
        return ()
    return input_warnings(info.inputs, version.body)


def plan_activation(
    state: PromptState, move: Move, command: Command, now: datetime, *, force: bool
) -> Activation:
    """Plan the activation of a version: check it, seal it if needed, move VERSION.

    Args:
        state: The prompt as read from disk. It must have loaded cleanly.
        move: The version to activate, from ``resolve_move``.
        command: The command that was run.
        now: The current time, which becomes ``sealed_at`` of a draft.
        force: Whether an unedited copy of the parent may be activated.

    Returns:
        The plan and the summary line. A move to the active version changes nothing.

    Raises:
        PromptverseError: If the direction is wrong, a sealed version was edited, or
            a draft is not ready.
    """
    active = state.active
    if move.target == active:
        return Activation(Plan(), move.note or "already active", False)
    graph = build_graph(state.versions.values())
    target = state.versions[move.target]
    check_direction(graph, active, target.id, command)
    verify_seal(target)
    operations: list[WriteFile] = []
    sealed_now = not target.is_sealed
    if sealed_now:
        parent = state.versions.get(target.parent) if target.parent else None
        check_draft(target, parent, force)
        target = seal_version(target, now)
        path = state.path / f"{target.id}{VERSION_SUFFIX}"
        operations.append(
            WriteFile(path, render_document(version_to_document(target)), is_new=False)
        )
    operations.append(
        WriteFile(state.path / ACTIVE_FILE, render_active(target.id), is_new=False)
    )
    arrow = f"{active or 'none'} -> {target.id}"
    return Activation(
        plan=Plan(operations=tuple(operations)),
        summary=f"{command}: {arrow}{' (sealed)' if sealed_now else ''}",
        changed=True,
        warnings=_input_warnings(state, target),
    )


def plan_seal(
    state: PromptState, target_id: str, now: datetime, *, force: bool
) -> Activation:
    """Plan sealing one version without activating it.

    A draft runs the draft checks and is sealed. A sealed version whose hash still
    matches is left alone. One whose content changed after sealing is refused,
    unless ``force`` asks for the seal to be recomputed, which also resets
    ``sealed_at``.

    Args:
        state: The prompt as read from disk. It must have loaded cleanly.
        target_id: The version to seal. It must exist.
        now: The current time, which becomes ``sealed_at``.
        force: Whether to bypass the unedited-copy check of a draft, or to repair a
            seal that no longer matches.

    Returns:
        The plan and the summary line. A warning says so when the repaired version
        is the active one, because the live prompt changed.

    Raises:
        PromptverseError: With ``E_SEAL_MISMATCH`` for a changed seal without
            ``force``, or the draft errors for a draft that is not ready.
    """
    target = state.versions[target_id]
    if target.sha256 is not None:
        if compute_hash(target.body, target.config) == target.sha256:
            return Activation(Plan(), f"seal: {target.id} is already sealed", False)
        if not force:
            verify_seal(target)
        outcome = "re-sealed"
        warnings = (
            ("the active version was changed, so the live prompt is different now",)
            if state.active == target.id
            else ()
        )
    else:
        parent = state.versions.get(target.parent) if target.parent else None
        check_draft(target, parent, force)
        outcome = "sealed"
        warnings = ()
    sealed = seal_version(target, now)
    path = state.path / f"{sealed.id}{VERSION_SUFFIX}"
    plan = Plan(
        operations=(
            WriteFile(path, render_document(version_to_document(sealed)), is_new=False),
        )
    )
    return Activation(plan, f"seal: {sealed.id} ({outcome})", True, warnings)
