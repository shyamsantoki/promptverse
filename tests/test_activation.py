"""Tests for moving the VERSION pointer."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from builders import FIRST, SECOND, THIRD, make_version

from promptverse.activation import (
    Command,
    check_direction,
    seal_version,
    verify_seal,
)
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import Graph, build_graph
from promptverse.hashing import compute_hash
from promptverse.model import Version

FOURTH = "20251203T090000Z"


def forked_graph() -> Graph:
    """Build A with children B and D, and C below B."""
    return build_graph(
        [
            make_version(FIRST, None),
            make_version(SECOND, FIRST),
            make_version(THIRD, SECOND),
            make_version(FOURTH, FIRST),
        ]
    )


@pytest.mark.parametrize(
    ("active", "target"),
    [(None, THIRD), (FIRST, SECOND), (FIRST, THIRD), (SECOND, THIRD)],
)
def test_upgrade_may_go_to_a_descendant_or_anywhere_when_nothing_is_active(
    active: str | None, target: str
) -> None:
    """Moving down the tree is allowed, and with nothing active every version is."""
    check_direction(forked_graph(), active, target, Command.UPGRADE)


@pytest.mark.parametrize(
    ("active", "target"), [(THIRD, SECOND), (THIRD, FIRST), (SECOND, FIRST)]
)
def test_downgrade_may_go_to_an_ancestor(active: str, target: str) -> None:
    """Moving up the tree is allowed."""
    check_direction(forked_graph(), active, target, Command.DOWNGRADE)


def test_upgrade_to_an_ancestor_names_the_downgrade_command() -> None:
    """The wrong direction says which command to use instead."""
    with pytest.raises(PromptverseError) as caught:
        check_direction(forked_graph(), THIRD, FIRST, Command.UPGRADE)

    assert caught.value.code is ErrorCode.WRONG_DIRECTION
    assert (
        caught.value.message
        == f"{FIRST} is above the active version, upgrade cannot go there"
    )
    assert caught.value.hints == (f"use: prompt downgrade {FIRST}",)


def test_downgrade_to_a_descendant_names_the_upgrade_command() -> None:
    """The mirror case."""
    with pytest.raises(PromptverseError) as caught:
        check_direction(forked_graph(), FIRST, THIRD, Command.DOWNGRADE)

    assert caught.value.code is ErrorCode.WRONG_DIRECTION
    assert caught.value.hints == (f"use: prompt upgrade {THIRD}",)


@pytest.mark.parametrize("command", [Command.UPGRADE, Command.DOWNGRADE])
def test_a_move_to_another_branch_names_the_fork_point_to_go_back_to(
    command: Command,
) -> None:
    """There is no lateral move, so the error points at the common ancestor."""
    with pytest.raises(PromptverseError) as caught:
        check_direction(forked_graph(), THIRD, FOURTH, command)

    assert caught.value.code is ErrorCode.NOT_RELATED
    assert caught.value.message == (
        f"{FOURTH} is on another branch than the active version {THIRD}"
    )
    assert caught.value.hints == (
        f"downgrade to {FIRST} [initial] a change, then go into the other branch",
    )


def test_unrelated_roots_have_no_fork_point_to_name() -> None:
    """Two separate trees share nothing."""
    graph = build_graph([make_version(FIRST, None), make_version(SECOND, None)])

    with pytest.raises(PromptverseError) as caught:
        check_direction(graph, FIRST, SECOND, Command.UPGRADE)

    assert caught.value.hints == ("the two versions share no ancestor",)


def test_downgrade_with_nothing_active_is_refused() -> None:
    """There is no version to go back from."""
    with pytest.raises(PromptverseError) as caught:
        check_direction(forked_graph(), None, FIRST, Command.DOWNGRADE)

    assert caught.value.code is ErrorCode.NO_ACTIVE
    assert caught.value.hints == ("run: prompt upgrade",)


@pytest.mark.parametrize("command", [Command.UPGRADE, Command.DOWNGRADE])
def test_the_version_that_is_already_active_is_not_judged(command: Command) -> None:
    """The caller reports it as already active, so no direction error here."""
    check_direction(forked_graph(), SECOND, SECOND, command)


PARENT = make_version(FIRST, None, body="Hello\n", config={"model": "gpt-4o"})
NOW = datetime(2025, 12, 4, 16, 30, 0, 500_000, tzinfo=UTC)


def draft(
    body: str = "Hello there\n", config: dict[str, object] | None = None
) -> Version:
    """Build a draft child of PARENT."""
    return make_version(SECOND, FIRST, body=body, config=config or {"model": "gpt-4o"})


def test_seal_version_sets_the_hash_and_the_time_to_the_second() -> None:
    """The hash is of body and config, and the time is in ID format."""
    sealed = seal_version(draft(), NOW)

    assert sealed.sha256 == compute_hash("Hello there\n", {"model": "gpt-4o"})
    assert sealed.sealed_at == "20251204T163000Z"
    assert sealed.is_sealed


def test_seal_version_stores_the_body_with_lf_newlines() -> None:
    """What is hashed is what is written."""
    sealed = seal_version(draft(body="a\r\nb\r\n"), NOW)

    assert sealed.body == "a\nb\n"
    assert sealed.sha256 == compute_hash("a\nb\n", {"model": "gpt-4o"})


def test_seal_version_leaves_the_other_fields_alone() -> None:
    """Only the seal fields change."""
    original = draft()

    sealed = seal_version(original, NOW)

    assert replace(sealed, sha256=None, sealed_at=None) == original


def test_verify_seal_accepts_a_draft_and_an_intact_sealed_version() -> None:
    """Nothing to check, or a matching hash."""
    verify_seal(draft())
    verify_seal(seal_version(draft(), NOW))


def test_verify_seal_rejects_a_version_edited_after_sealing() -> None:
    """E_SEAL_MISMATCH with both ways out."""
    edited = replace(seal_version(draft(), NOW), body="changed\n")

    with pytest.raises(PromptverseError) as caught:
        verify_seal(edited)

    assert caught.value.code is ErrorCode.SEAL_MISMATCH
    assert caught.value.message == f"{SECOND} was edited after it was sealed"
    assert caught.value.hints == (
        "create a new version with: prompt update",
        "or repair the seal with: prompt seal --force",
    )
