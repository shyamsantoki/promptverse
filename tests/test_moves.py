"""Tests for resolving the target of an upgrade or a downgrade."""

import pytest
from builders import FIRST, SECOND, THIRD, make_version

from promptverse.activation import Command
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import Graph, build_graph
from promptverse.moves import Move, resolve_move

FOURTH = "20251203T090000Z"
FIFTH = "20251204T090000Z"


def line_graph() -> Graph:
    """Build a straight line A, B, C."""
    return build_graph(
        [
            make_version(FIRST, None),
            make_version(SECOND, FIRST),
            make_version(THIRD, SECOND),
        ]
    )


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


def move(
    graph: Graph,
    active: str | None,
    token: str | None,
    command: Command,
    tags: dict[str, str] | None = None,
) -> Move:
    """Resolve a move with no tags unless given."""
    return resolve_move(graph, tags or {}, active, token, command)


def error_of(
    graph: Graph, active: str | None, token: str | None, command: Command
) -> PromptverseError:
    """Run a move that must fail and return its error."""
    with pytest.raises(PromptverseError) as caught:
        move(graph, active, token, command)
    return caught.value


@pytest.mark.parametrize("token", [None, "head"])
def test_upgrade_defaults_to_the_one_reachable_head(token: str | None) -> None:
    """On a line, head is the last version."""
    assert move(line_graph(), FIRST, token, Command.UPGRADE) == Move(THIRD)


def test_upgrade_head_with_nothing_active_picks_the_only_head() -> None:
    """A single-branch prompt has one head to go to."""
    assert move(line_graph(), None, None, Command.UPGRADE) == Move(THIRD)


def test_upgrade_head_at_a_head_is_a_no_op_that_mentions_other_branches() -> None:
    """The note says so, and lists heads on other branches."""
    assert move(forked_graph(), THIRD, "head", Command.UPGRADE) == Move(
        THIRD, f"already at head, other heads: {FOURTH}"
    )
    assert move(line_graph(), THIRD, "head", Command.UPGRADE) == Move(
        THIRD, "already at head"
    )


def test_upgrade_head_lists_every_candidate_when_there_are_several() -> None:
    """E_MULTIPLE_HEADS describes each one."""
    error = error_of(forked_graph(), FIRST, "head", Command.UPGRADE)

    assert error.code is ErrorCode.MULTIPLE_HEADS
    assert error.message == "2 heads can be reached, so 'head' is ambiguous"
    assert error.hints == (f"{THIRD} [fix] a change", f"{FOURTH} [fix] a change")


def test_upgrade_head_with_nothing_active_and_a_fork_is_ambiguous() -> None:
    """With no active version every head is a candidate."""
    assert (
        error_of(forked_graph(), None, None, Command.UPGRADE).code
        is ErrorCode.MULTIPLE_HEADS
    )


def test_upgrade_head_of_an_empty_prompt_says_there_are_no_versions() -> None:
    """Nothing to go to."""
    error = error_of(build_graph([]), None, "head", Command.UPGRADE)

    assert (error.code, error.message) == (
        ErrorCode.VERSION_NOT_FOUND,
        "the prompt has no versions",
    )
