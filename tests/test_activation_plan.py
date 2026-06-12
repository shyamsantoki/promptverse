"""Tests for planning an upgrade or a downgrade."""

from datetime import UTC, datetime

from builders import FIRST, SECOND, make_state, make_version

from promptverse.activation import Activation, Command, Move, plan_activation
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
