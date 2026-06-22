"""Tests for planning a new draft version."""

from datetime import UTC, datetime

import pytest
from builders import FIRST, SECOND, THIRD, make_state, make_version

from promptverse.authoring import plan_update, select_parent, validate_type
from promptverse.changelog import render_line
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.model import Version, version_from_document
from promptverse.plan import Operation, WriteFile
from promptverse.promptdoc import PromptInfo, render_prompt_md
from promptverse.store import PromptState

TYPES = ("fix", "feature", "refactor", "chore")
NOW = datetime(2025, 12, 5, 9, 0, 0, tzinfo=UTC)
NEW_ID = "20251205T090000Z"


def test_validate_type_accepts_a_configured_type() -> None:
    """Any type in the list passes."""
    assert [validate_type(name, TYPES) for name in TYPES] == list(TYPES)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("initial", "is reserved for roots"),
        ("nonsense", "is not configured"),
        ("", "is not configured"),
    ],
)
def test_validate_type_rejects_initial_and_unknown_types(
    name: str, reason: str
) -> None:
    """E_BAD_TYPE lists the types that are allowed."""
    with pytest.raises(PromptverseError) as caught:
        validate_type(name, TYPES)

    assert caught.value.code is ErrorCode.BAD_TYPE
    assert caught.value.message == f"the type '{name}' {reason}"
    assert caught.value.hints == ("types are: fix, feature, refactor, chore",)


def two_versions() -> list[Version]:
    """Build a sealed root and a sealed child."""
    return [
        make_version(FIRST, None, body="One\n", sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
    ]


def test_select_parent_defaults_to_the_active_version() -> None:
    """No --version means derive from what is live."""
    state = make_state(*two_versions(), active=SECOND)

    assert select_parent(state, None) == SECOND


def test_select_parent_resolves_a_given_target_by_id_prefix_or_tag() -> None:
    """A plain target names the parent."""
    state = make_state(*two_versions(), active=SECOND, tags={"stable": FIRST})

    assert [select_parent(state, token) for token in (FIRST, "20251130", "stable")] == [
        FIRST
    ] * 3


def test_select_parent_needs_a_version_when_nothing_is_active() -> None:
    """E_NO_ACTIVE with the flag to pass."""
    with pytest.raises(PromptverseError) as caught:
        select_parent(make_state(*two_versions()), None)

    assert caught.value.code is ErrorCode.NO_ACTIVE
    assert caught.value.hints == ("pass --version PARENT",)


def test_select_parent_reports_a_pointer_to_a_missing_version() -> None:
    """VERSION naming nothing is not guessed around."""
    with pytest.raises(PromptverseError) as caught:
        select_parent(make_state(*two_versions(), active="20251209T000000Z"), None)

    assert caught.value.code is ErrorCode.ACTIVE_MISSING


def with_prompt_md(
    state_versions: list[Version], active: str | None = None
) -> PromptState:
    """Build a state whose PROMPT.md has a current changelog."""
    text = render_prompt_md(PromptInfo("bot", None, (), (), ()), state_versions)
    return make_state(*state_versions, active=active, prompt_md=text)


def written(new_plan_operations: tuple[Operation, ...]) -> dict[str, str]:
    """Map the file name of each write in a plan to its content."""
    return {
        op.path.name: op.content
        for op in new_plan_operations
        if isinstance(op, WriteFile)
    }


def test_plan_update_writes_a_draft_child_with_the_parents_body_and_config() -> None:
    """The new file copies body and config, has no seal, and names its parent."""
    parent = make_version(
        SECOND, FIRST, body="Two\n", config={"model": "gpt-4o"}, sealed=True
    )
    state = make_state(make_version(FIRST, None, sealed=True), parent, active=SECOND)

    new = plan_update(state, SECOND, "reworded", "fix", NOW)
    created = written(new.plan.operations)[f"{NEW_ID}.md"]
    version = version_from_document(NEW_ID, parse_document(created, "v.md"), "v.md")

    assert (new.version_id, new.parent_id) == (NEW_ID, SECOND)
    assert (version.type, version.message, version.parent) == (
        "fix",
        "reworded",
        SECOND,
    )
    assert (version.body, version.config, version.is_sealed) == (
        "Two\n",
        {"model": "gpt-4o"},
        False,
    )


def test_plan_update_never_touches_the_version_pointer() -> None:
    """Only the version file and PROMPT.md are written."""
    state = with_prompt_md(two_versions(), active=SECOND)

    new = plan_update(state, SECOND, "reworded", "fix", NOW)

    assert set(written(new.plan.operations)) == {f"{NEW_ID}.md", "PROMPT.md"}


def test_plan_update_adds_the_new_line_to_the_changelog() -> None:
    """The region is regenerated with the new version last."""
    state = with_prompt_md(two_versions(), active=SECOND)

    new = plan_update(state, SECOND, "reworded", "feature", NOW)

    changelog = written(new.plan.operations)["PROMPT.md"]
    assert (
        f"{SECOND} -> {NEW_ID} (2025-12-05 09:00 UTC) [feature]: reworded\n"
        in changelog
    )
    assert render_line(state.versions[SECOND]) in changelog


def test_plan_update_derives_from_any_version_not_only_the_active_one() -> None:
    """A branch can start from an older sealed version."""
    state = with_prompt_md(two_versions(), active=SECOND)

    new = plan_update(state, FIRST, "other idea", "fix", NOW)

    assert new.parent_id == FIRST
    assert f"{FIRST} -> {NEW_ID}" in written(new.plan.operations)["PROMPT.md"]


def test_plan_update_reports_the_drafts_that_already_exist() -> None:
    """The caller asks for confirmation when this is not empty."""
    versions = [*two_versions(), make_version(THIRD, SECOND, body="Draft\n")]
    state = with_prompt_md(versions, active=SECOND)

    assert plan_update(state, SECOND, "m", "fix", NOW).drafts == (THIRD,)
    assert (
        plan_update(
            with_prompt_md(two_versions(), SECOND), SECOND, "m", "fix", NOW
        ).drafts
        == ()
    )


def test_plan_update_moves_past_a_parent_id_that_is_not_earlier_than_the_clock() -> (
    None
):
    """A parent from the future still gets a later child, so IDs sort correctly."""
    future = make_version("20271231T000000Z", None, body="x\n", sealed=True)
    state = make_state(
        future, prompt_md=render_prompt_md(PromptInfo(None, None, (), (), ()), [future])
    )

    assert (
        plan_update(state, future.id, "m", "fix", NOW).version_id == "20271231T000001Z"
    )


def test_plan_update_rejects_a_bad_message() -> None:
    """E_BAD_MESSAGE, before anything is planned."""
    with pytest.raises(PromptverseError) as caught:
        plan_update(with_prompt_md(two_versions()), SECOND, "two\nlines", "fix", NOW)

    assert caught.value.code is ErrorCode.BAD_MESSAGE


def test_plan_update_warns_when_the_changelog_markers_are_missing() -> None:
    """The version is still created and PROMPT.md is left alone."""
    state = make_state(
        *two_versions(), prompt_md="---\nname: bot\n---\n\nno markers here\n"
    )

    new = plan_update(state, SECOND, "m", "fix", NOW)

    assert set(written(new.plan.operations)) == {f"{NEW_ID}.md"}
    assert new.warnings == (
        "warning[W_CHANGELOG_MARKERS]: PROMPT.md has no changelog markers, "
        "so the changelog is stale",
    )


def test_plan_update_skips_the_changelog_when_there_is_no_prompt_md() -> None:
    """Update does not invent a missing file, validate reports it."""
    new = plan_update(make_state(*two_versions()), SECOND, "m", "fix", NOW)

    assert set(written(new.plan.operations)) == {f"{NEW_ID}.md"}
    assert new.warnings == ()
