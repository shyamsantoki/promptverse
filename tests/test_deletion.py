"""Tests for planning the deletion of a version."""

from pathlib import Path

import pytest
from builders import FIRST, SECOND, THIRD, make_state, make_version, write_prompt

from promptverse.apply import apply_plan
from promptverse.changelog import render_line
from promptverse.deletion import plan_delete
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.model import Version, version_from_document
from promptverse.plan import DeleteFile, Operation, WriteFile
from promptverse.promptdoc import PromptInfo, render_prompt_md
from promptverse.store import PromptState, read_prompt
from promptverse.validate import validate_prompt

FOURTH = "20251203T090000Z"
FIFTH = "20251204T090000Z"


def line() -> list[Version]:
    """Build a straight line A, B, C, all sealed."""
    return [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version(THIRD, SECOND, body="Three\n", sealed=True),
    ]


def state_of(
    versions: list[Version],
    active: str | None = None,
    tags: dict[str, str] | None = None,
) -> PromptState:
    """Build a state whose PROMPT.md has a current changelog."""
    text = render_prompt_md(PromptInfo("bot", None, (), (), ()), versions)
    return make_state(*versions, active=active, tags=tags, prompt_md=text)


def deleted_files(operations: tuple[Operation, ...]) -> list[str]:
    """List the names of the files a plan deletes."""
    return [op.path.name for op in operations if isinstance(op, DeleteFile)]


def written(operations: tuple[Operation, ...]) -> dict[str, str]:
    """Map the file name of each write in a plan to its content."""
    return {op.path.name: op.content for op in operations if isinstance(op, WriteFile)}


def refusal(
    state: PromptState, target: str, *, cascade: bool = False
) -> PromptverseError:
    """Plan a deletion that must be refused and return the error."""
    with pytest.raises(PromptverseError) as caught:
        plan_delete(state, target, cascade=cascade)
    return caught.value


def test_deleting_a_middle_version_gives_its_children_its_parent() -> None:
    """The child is rewritten with the grandparent, and its seal is kept."""
    change = plan_delete(state_of(line()), SECOND, cascade=False)

    assert deleted_files(change.plan.operations) == [f"{SECOND}.md"]
    assert change.plan.notes[0] == f"parent of {THIRD}: {SECOND} -> {FIRST}"
    child = written(change.plan.operations)[f"{THIRD}.md"]
    rewritten = version_from_document(THIRD, parse_document(child, "v.md"), "v.md")
    assert (rewritten.parent, rewritten.sha256) == (FIRST, line()[2].sha256)
    assert change.summary == f"deleted {SECOND}"


def test_deleting_a_leaf_rewrites_no_other_version() -> None:
    """Nothing is below it, so only the changelog changes besides the delete."""
    change = plan_delete(state_of(line()), THIRD, cascade=False)

    assert deleted_files(change.plan.operations) == [f"{THIRD}.md"]
    assert set(written(change.plan.operations)) == {"PROMPT.md"}


def test_every_child_of_a_deleted_version_is_reparented() -> None:
    """A fork below the deleted version moves up as a whole."""
    versions = [*line(), make_version(FOURTH, SECOND, body="Four\n", sealed=True)]

    change = plan_delete(state_of(versions), SECOND, cascade=False)

    assert change.plan.notes[:2] == (
        f"parent of {THIRD}: {SECOND} -> {FIRST}",
        f"parent of {FOURTH}: {SECOND} -> {FIRST}",
    )


def test_deleting_a_root_with_one_child_promotes_the_child() -> None:
    """The child gets ROOT as its parent."""
    change = plan_delete(state_of(line()), FIRST, cascade=False)

    assert change.plan.notes[0] == f"parent of {SECOND}: {FIRST} -> ROOT"
    promoted = written(change.plan.operations)[f"{SECOND}.md"]
    assert "parent: ROOT\n" in promoted


def test_a_promoted_root_becomes_initial_and_keeps_its_seal() -> None:
    """Every root has the initial type, and the hash does not cover the type."""
    change = plan_delete(state_of(line()), FIRST, cascade=False)

    assert change.plan.notes[1] == f"type of {SECOND}: fix -> initial"
    promoted = written(change.plan.operations)[f"{SECOND}.md"]
    root = version_from_document(SECOND, parse_document(promoted, "v.md"), "v.md")
    assert (root.type, root.sha256) == ("initial", line()[1].sha256)


def test_children_of_a_deleted_non_root_keep_their_type() -> None:
    """Only a promotion to root changes the type."""
    change = plan_delete(state_of(line()), SECOND, cascade=False)

    assert change.plan.notes == (f"parent of {THIRD}: {SECOND} -> {FIRST}",)


def test_deleting_a_root_with_several_children_lists_them() -> None:
    """E_ROOT_HAS_BRANCHES, with each child described."""
    versions = [*line()[:2], make_version(FOURTH, FIRST, body="Other\n", sealed=True)]

    error = refusal(state_of(versions), FIRST)

    assert error.code is ErrorCode.ROOT_HAS_BRANCHES
    assert error.message == "the root has 2 children, so it would leave several roots"
    assert error.hints == (f"{SECOND} [fix] a change", f"{FOURTH} [fix] a change")


@pytest.mark.parametrize("target", [FIRST, SECOND])
def test_deleting_the_only_version_is_refused_with_a_hint_about_destroy(
    target: str,
) -> None:
    """E_LAST_VERSION, even with --cascade."""
    state = state_of([make_version(FIRST, None, sealed=True)])

    error = refusal(state, FIRST, cascade=True)

    assert error.code is ErrorCode.LAST_VERSION
    assert "prompt destroy" in error.hints[0]


def test_cascade_on_the_root_is_refused_with_a_hint_about_destroy() -> None:
    """E_ROOT_CASCADE, and it takes priority over the other root rules."""
    error = refusal(state_of(line()), FIRST, cascade=True)

    assert error.code is ErrorCode.ROOT_CASCADE
    assert "prompt destroy" in error.hints[0]


def test_cascade_deletes_the_subtree_and_reparents_nothing() -> None:
    """Descendants go, and no surviving version is rewritten."""
    versions = [*line(), make_version(FOURTH, THIRD, body="Four\n", sealed=True)]

    change = plan_delete(state_of(versions), SECOND, cascade=True)

    assert deleted_files(change.plan.operations) == [
        f"{SECOND}.md",
        f"{THIRD}.md",
        f"{FOURTH}.md",
    ]
    assert set(written(change.plan.operations)) == {"PROMPT.md"}
    assert change.summary == "deleted 3 versions"
    assert not any(note.startswith("parent of") for note in change.plan.notes)


def test_deleting_the_active_version_moves_version_to_the_nearest_sealed_ancestor() -> (
    None
):
    """A draft in between is skipped."""
    versions = [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n"),
        make_version(THIRD, SECOND, body="Three\n", sealed=True),
    ]

    change = plan_delete(state_of(versions, active=THIRD), THIRD, cascade=False)

    assert written(change.plan.operations)["VERSION"] == f"{FIRST}\n"
    assert f"VERSION: {THIRD} -> {FIRST}" in change.plan.notes


def test_deleting_the_active_version_with_no_sealed_ancestor_empties_version() -> None:
    """The pointer is cleared, not left dangling."""
    change = plan_delete(state_of(line(), active=FIRST), FIRST, cascade=False)

    assert written(change.plan.operations)["VERSION"] == ""
    assert f"VERSION: {FIRST} -> none" in change.plan.notes


def test_cascade_through_the_active_version_uses_a_surviving_ancestor() -> None:
    """Deleted versions between the target and the active one are skipped."""
    versions = [*line(), make_version(FOURTH, THIRD, body="Four\n", sealed=True)]

    change = plan_delete(state_of(versions, active=FOURTH), THIRD, cascade=True)

    assert written(change.plan.operations)["VERSION"] == f"{SECOND}\n"


def test_version_is_left_alone_when_the_active_version_survives() -> None:
    """Only the changelog, and no VERSION write."""
    change = plan_delete(state_of(line(), active=THIRD), SECOND, cascade=False)

    assert "VERSION" not in written(change.plan.operations)


def test_tags_on_deleted_versions_are_removed_and_reported() -> None:
    """The others are kept."""
    state = state_of(line(), tags={"old": SECOND, "new": THIRD})

    change = plan_delete(state, SECOND, cascade=False)

    assert written(change.plan.operations)["TAGS"] == f"new {THIRD}\n"
    assert f"remove tag old (was {SECOND})" in change.plan.notes


def test_removing_the_last_tag_deletes_the_tags_file() -> None:
    """No empty TAGS file is left."""
    change = plan_delete(state_of(line(), tags={"old": SECOND}), SECOND, cascade=False)

    assert "TAGS" in deleted_files(change.plan.operations)


def test_the_changelog_drops_the_deleted_lines_and_shows_new_parents() -> None:
    """Regenerated from what survives."""
    change = plan_delete(state_of(line()), SECOND, cascade=False)

    changelog = written(change.plan.operations)["PROMPT.md"]
    assert render_line(line()[1]) not in changelog
    assert f"{FIRST} -> {THIRD}" in changelog


def test_missing_changelog_markers_only_warn() -> None:
    """The deletion still goes ahead."""
    state = make_state(*line(), prompt_md="---\nname: bot\n---\n\nplain\n")

    change = plan_delete(state, THIRD, cascade=False)

    assert "PROMPT.md" not in written(change.plan.operations)
    assert change.warnings[0].startswith("warning[W_CHANGELOG_MARKERS]")


def test_a_deletion_applied_to_disk_leaves_a_prompt_that_validates_clean(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 16: children seals still verify after reparenting."""
    write_prompt(tmp_path, "bot", line(), active=THIRD, tags={"stable": SECOND})
    state = read_prompt(tmp_path, "bot")

    apply_plan(plan_delete(state, SECOND, cascade=False).plan, tmp_path)
    after = read_prompt(tmp_path, "bot")

    assert sorted(after.versions) == [FIRST, THIRD]
    assert after.versions[THIRD].parent == FIRST
    assert (after.active, dict(after.tags)) == (THIRD, {})
    assert validate_prompt(after) == []
