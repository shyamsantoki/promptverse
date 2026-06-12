"""Moving the VERSION pointer: direction rules, draft checks and sealing."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from promptverse.authoring import TEMPLATE_BODY
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import (
    Graph,
    describe_version,
    is_strict_ancestor,
    lowest_common_ancestor,
)
from promptverse.hashing import compute_hash, normalize_newlines
from promptverse.ids import format_id
from promptverse.model import Version
from promptverse.placeholders import find_placeholders
from promptverse.plan import Plan
from promptverse.promptdoc import parse_prompt_info
from promptverse.store import PROMPT_FILE, PromptState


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


def _input_warnings(state: PromptState, version: Version) -> tuple[str, ...]:
    """List placeholders in a body that PROMPT.md does not declare as inputs.

    Nothing is reported when PROMPT.md is missing, unreadable or declares no
    inputs, because a broken description must not stop an activation.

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
    if not info.inputs:
        return ()
    declared = {item.name for item in info.inputs}
    return tuple(
        f"the body uses the placeholder '{name}', which is not listed under inputs"
        for name in find_placeholders(version.body)
        if name not in declared
    )
