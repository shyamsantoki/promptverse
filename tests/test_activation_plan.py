"""Tests for planning an upgrade or a downgrade."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from builders import FIRST, SECOND, make_state, make_version

from promptverse.activation import (
    Activation,
    Command,
    Move,
    input_warnings,
    plan_activation,
)
from promptverse.apply import apply_plan
from promptverse.authoring import plan_add
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.graph import build_graph
from promptverse.hashing import compute_hash
from promptverse.model import version_from_document
from promptverse.moves import resolve_move
from promptverse.plan import Operation, WriteFile
from promptverse.promptdoc import PromptInfo, PromptInput
from promptverse.store import PromptState, read_prompt
from promptverse.template import TEMPLATE_BODY
from promptverse.validate import validate_prompt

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


def prompt_md_with_inputs(*names: str) -> str:
    """Build a PROMPT.md that declares the given inputs."""
    lines = "".join(f"  - name: {name}\n" for name in names)
    markers = "<!-- changelog:start -->\n<!-- changelog:end -->\n"
    return f"---\ninputs:\n{lines}---\n\n{markers}"


def test_placeholders_missing_from_the_inputs_become_warnings() -> None:
    """Warnings do not stop the move."""
    body = f"Ask {DOLLAR}{{question}} in a {DOLLAR}{{tone}} tone\n"
    state = make_state(
        make_version(FIRST, None, body=body),
        prompt_md=prompt_md_with_inputs("question"),
    )

    result = activate(state, FIRST)

    assert result.changed is True
    assert result.warnings == (
        "warning[W_UNDECLARED_INPUT]: the body uses the placeholder 'tone', "
        "which is not listed under inputs",
    )


@pytest.mark.parametrize(
    "prompt_md",
    [
        None,
        prompt_md_with_inputs(),
        "no front matter at all",
        prompt_md_with_inputs("question"),
    ],
)
def test_no_input_warnings_without_declared_inputs_a_readable_file_or_a_match(
    prompt_md: str | None,
) -> None:
    """Nothing to compare against, or everything matches."""
    body = f"Ask {DOLLAR}{{question}}\n"
    state = make_state(make_version(FIRST, None, body=body), prompt_md=prompt_md)

    assert activate(state, FIRST).warnings == ()


def test_a_prompt_activated_on_disk_validates_clean(tmp_path: Path) -> None:
    """Add, edit, upgrade and validate: the whole cycle leaves nothing to report."""
    new = plan_add(
        tmp_path,
        "onboarding",
        PromptInfo(None, None, (), (), ()),
        "Initial version",
        "TODO\n",
        NOW,
        "t1",
        exists=False,
    )
    apply_plan(new.plan, tmp_path)
    version_file = tmp_path / "onboarding" / f"{new.version_id}.md"
    version_file.write_text(version_file.read_text().replace("TODO", "Hello there"))

    state = read_prompt(tmp_path, "onboarding")
    graph = build_graph(state.versions.values())
    move = resolve_move(graph, state.tags, state.active, None, Command.UPGRADE)
    result = plan_activation(state, move, Command.UPGRADE, NOW, force=False)
    apply_plan(result.plan, tmp_path)

    reread = read_prompt(tmp_path, "onboarding")
    assert reread.active == new.version_id
    assert reread.versions[new.version_id].is_sealed
    assert validate_prompt(reread) == []


def test_input_warnings_lists_undeclared_placeholders_in_order_of_first_use() -> None:
    """Declared names are skipped and repeats are listed once."""
    body = f"{DOLLAR}{{b}} {DOLLAR}{{a}} {DOLLAR}{{b}} {DOLLAR}{{c}}"

    warnings = input_warnings([PromptInput("a")], body)

    assert [w.split("'")[1] for w in warnings] == ["b", "c"]


def test_input_warnings_is_empty_without_declared_inputs() -> None:
    """Nothing to compare against."""
    assert input_warnings([], f"{DOLLAR}{{a}}") == ()
