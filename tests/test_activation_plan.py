"""Tests for planning an upgrade or a downgrade."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from builders import FIRST, SECOND, make_state, make_version

from promptverse.activation import Activation, Command, Move, plan_activation
from promptverse.authoring import TEMPLATE_BODY
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.hashing import compute_hash
from promptverse.model import version_from_document
from promptverse.plan import Operation, WriteFile
from promptverse.store import PromptState

NOW = datetime(2025, 12, 4, 16, 30, 0, tzinfo=UTC)
DOLLAR = chr(36)


def written(activation_plan: tuple[Operation, ...]) -> dict[str, str]:
    """Map the file name of each write in a plan to its content."""
    return {
        op.path.name: op.content for op in activation_plan if isinstance(op, WriteFile)
    }


def activate(
    state: PromptState,
    target: str,
    command: Command = Command.UPGRADE,
    *,
    force: bool = False,
) -> Activation:
    """Plan the activation of a version by ID."""
    return plan_activation(state, Move(target), command, NOW, force=force)


def test_upgrading_a_draft_seals_it_and_moves_the_pointer() -> None:
    """Two files are written: the sealed version and VERSION."""
    state = make_state(make_version(FIRST, None, body="Hello\n"))

    result = activate(state, FIRST)
    files = written(result.plan.operations)

    assert result.summary == f"upgrade: none -> {FIRST} (sealed)"
    assert result.changed is True
    assert files["VERSION"] == f"{FIRST}\n"
    sealed = version_from_document(
        FIRST, parse_document(files[f"{FIRST}.md"], "v.md"), "v.md"
    )
    assert sealed.sha256 == compute_hash("Hello\n", None)
    assert sealed.sealed_at == "20251204T163000Z"


def test_upgrading_to_an_already_sealed_version_only_moves_the_pointer() -> None:
    """A sealed version is never rewritten."""
    state = make_state(
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, body="Changed\n", sealed=True),
        active=FIRST,
    )

    result = activate(state, SECOND)

    assert result.summary == f"upgrade: {FIRST} -> {SECOND}"
    assert set(written(result.plan.operations)) == {"VERSION"}


def test_downgrading_onto_a_draft_ancestor_seals_it_first() -> None:
    """An activated version is always sealed, even one that was never activated."""
    state = make_state(
        make_version(FIRST, None, body="Hello\n"),
        make_version(SECOND, FIRST, body="Hello there\n", sealed=True),
        active=SECOND,
    )

    result = activate(state, FIRST, Command.DOWNGRADE)

    assert result.summary == f"downgrade: {SECOND} -> {FIRST} (sealed)"
    assert set(written(result.plan.operations)) == {f"{FIRST}.md", "VERSION"}


def test_moving_to_the_active_version_changes_nothing() -> None:
    """The plan is empty and the summary says so."""
    state = make_state(make_version(FIRST, None, sealed=True), active=FIRST)

    result = activate(state, FIRST)

    assert (result.summary, result.changed, result.plan.operations) == (
        "already active",
        False,
        (),
    )


def test_a_note_from_the_move_replaces_already_active() -> None:
    """``already at head`` is what the user sees at a head."""
    state = make_state(make_version(FIRST, None, sealed=True), active=FIRST)

    result = plan_activation(
        state, Move(FIRST, "already at head"), Command.UPGRADE, NOW, force=False
    )

    assert (result.summary, result.changed) == ("already at head", False)


def test_a_move_in_the_wrong_direction_is_refused() -> None:
    """The direction check runs before anything is planned."""
    state = make_state(
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
        active=SECOND,
    )

    with pytest.raises(PromptverseError) as caught:
        activate(state, FIRST, Command.UPGRADE)

    assert caught.value.code is ErrorCode.WRONG_DIRECTION


def test_a_sealed_version_edited_by_hand_is_refused() -> None:
    """E_SEAL_MISMATCH stops the move before VERSION changes."""
    tampered = replace(make_version(FIRST, None, sealed=True), body="edited\n")

    with pytest.raises(PromptverseError) as caught:
        activate(make_state(tampered), FIRST)

    assert caught.value.code is ErrorCode.SEAL_MISMATCH


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("", ErrorCode.EMPTY_BODY),
        (TEMPLATE_BODY, ErrorCode.UNEDITED_TEMPLATE),
    ],
)
def test_a_draft_that_is_empty_or_still_the_template_is_refused(
    body: str, code: ErrorCode
) -> None:
    """The draft checks apply to the root too."""
    with pytest.raises(PromptverseError) as caught:
        activate(make_state(make_version(FIRST, None, body=body)), FIRST)

    assert caught.value.code is code


def test_an_unedited_copy_needs_force() -> None:
    """The same body and config as the parent is refused, until forced."""
    state = make_state(
        make_version(FIRST, None, body="Hello\n", sealed=True),
        make_version(SECOND, FIRST, body="Hello\n"),
        active=FIRST,
    )

    with pytest.raises(PromptverseError) as caught:
        activate(state, SECOND)
    forced = activate(state, SECOND, force=True)

    assert caught.value.code is ErrorCode.UNEDITED_COPY
    assert forced.summary == f"upgrade: {FIRST} -> {SECOND} (sealed)"
