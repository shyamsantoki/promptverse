"""Tests for planning changes to the TAGS file."""

import pytest
from builders import FIRST, SECOND, make_state, make_version

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.model import Version
from promptverse.plan import DeleteFile, Operation, WriteFile
from promptverse.tagging import plan_tag_rm, plan_tag_set, select_tag_target


def versions() -> list[Version]:
    """Build a sealed root and a sealed child."""
    return [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
    ]


def tags_file(plan_operations: tuple[Operation, ...]) -> WriteFile:
    """Return the single write of a tag plan."""
    (operation,) = plan_operations
    assert isinstance(operation, WriteFile)
    return operation


def test_setting_a_new_tag_writes_the_file_and_says_tagged() -> None:
    """The file is created, with the tag on one line."""
    state = make_state(*versions())

    result = plan_tag_set(state, "prod", SECOND)

    assert (result.summary, result.changed) == (f"tagged prod: {SECOND}", True)
    write = tags_file(result.plan.operations)
    assert (write.path.name, write.content, write.is_new) == (
        "TAGS",
        f"prod {SECOND}\n",
        True,
    )


def test_setting_an_existing_tag_elsewhere_moves_it() -> None:
    """The message shows where it was and where it is now."""
    state = make_state(*versions(), tags={"prod": FIRST})

    result = plan_tag_set(state, "prod", SECOND)

    assert result.summary == f"moved prod: {FIRST} -> {SECOND}"
    write = tags_file(result.plan.operations)
    assert (write.content, write.is_new) == (f"prod {SECOND}\n", False)


def test_setting_a_tag_it_already_has_changes_nothing() -> None:
    """No plan, no write."""
    state = make_state(*versions(), tags={"prod": SECOND})

    result = plan_tag_set(state, "prod", SECOND)

    assert (result.summary, result.changed, result.plan.operations) == (
        f"prod already points at {SECOND}",
        False,
        (),
    )


def test_the_file_is_written_sorted_by_tag() -> None:
    """Other tags are kept, and the order is by tag name."""
    state = make_state(*versions(), tags={"zeta": FIRST, "beta": FIRST})

    content = tags_file(plan_tag_set(state, "alpha", SECOND).plan.operations).content

    assert content == f"alpha {SECOND}\nbeta {FIRST}\nzeta {FIRST}\n"


@pytest.mark.parametrize("name", ["head", "base", "Prod", "1x", "", "a b"])
def test_setting_an_invalid_or_reserved_tag_is_refused(name: str) -> None:
    """E_TAGS_FORMAT."""
    with pytest.raises(PromptverseError) as caught:
        plan_tag_set(make_state(*versions()), name, SECOND)

    assert caught.value.code is ErrorCode.TAGS_FORMAT


def test_a_draft_can_be_tagged() -> None:
    """Validate warns about it later, setting does not refuse."""
    state = make_state(make_version(FIRST, None, body="Draft\n"))

    assert plan_tag_set(state, "wip", FIRST).changed is True


def test_removing_a_tag_rewrites_the_file_without_it() -> None:
    """The others stay."""
    state = make_state(*versions(), tags={"prod": SECOND, "qa": FIRST})

    result = plan_tag_rm(state, "prod")

    assert result.summary == f"removed tag prod (was {SECOND})"
    assert tags_file(result.plan.operations).content == f"qa {FIRST}\n"


def test_removing_the_last_tag_deletes_the_file() -> None:
    """An empty TAGS file is never left behind."""
    state = make_state(*versions(), tags={"prod": SECOND})

    (operation,) = plan_tag_rm(state, "prod").plan.operations

    assert isinstance(operation, DeleteFile)
    assert operation.path.name == "TAGS"


def test_removing_a_tag_that_does_not_exist_lists_the_ones_that_do() -> None:
    """E_TAG_NOT_FOUND."""
    state = make_state(*versions(), tags={"qa": FIRST, "prod": SECOND})

    with pytest.raises(PromptverseError) as caught:
        plan_tag_rm(state, "nope")

    assert caught.value.code is ErrorCode.TAG_NOT_FOUND
    assert caught.value.message == "no tag named 'nope'"
    assert caught.value.hints == ("tags: prod, qa",)


def test_removing_from_a_prompt_with_no_tags_says_there_are_none() -> None:
    """The hint is still helpful."""
    with pytest.raises(PromptverseError) as caught:
        plan_tag_rm(make_state(*versions()), "prod")

    assert caught.value.hints == ("tags: none",)


def test_the_tag_target_defaults_to_the_active_version() -> None:
    """No --version means tag what is live."""
    assert select_tag_target(make_state(*versions(), active=SECOND), None) == SECOND


def test_the_tag_target_can_be_an_id_a_prefix_or_another_tag() -> None:
    """Plain targets, including tags, name the version."""
    state = make_state(*versions(), active=SECOND, tags={"stable": FIRST})

    assert [
        select_tag_target(state, token) for token in (FIRST, "20251130", "stable")
    ] == [FIRST] * 3


def test_tagging_with_nothing_active_needs_a_version() -> None:
    """E_NO_ACTIVE with the flag to pass."""
    with pytest.raises(PromptverseError) as caught:
        select_tag_target(make_state(*versions()), None)

    assert caught.value.code is ErrorCode.NO_ACTIVE
    assert caught.value.hints == ("pass --version TARGET",)


def test_tagging_with_a_pointer_to_a_missing_version_is_refused() -> None:
    """VERSION naming nothing is reported, not guessed around."""
    with pytest.raises(PromptverseError) as caught:
        select_tag_target(make_state(*versions(), active="20251209T000000Z"), None)

    assert caught.value.code is ErrorCode.ACTIVE_MISSING
