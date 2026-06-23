"""Tests for resolving the target of an upgrade or a downgrade."""

import pytest
from builders import FIRST, SECOND, THIRD, make_version

from promptverse.activation import Command, Move
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import Graph, build_graph
from promptverse.moves import resolve_diff_pair, resolve_move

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


@pytest.mark.parametrize(("token", "expected"), [("+1", SECOND), ("+2", THIRD)])
def test_upgrade_plus_n_follows_child_links(token: str, expected: str) -> None:
    """Each step needs exactly one child."""
    assert move(line_graph(), FIRST, token, Command.UPGRADE) == Move(expected)


def test_upgrade_plus_n_reports_a_fork_and_a_missing_child() -> None:
    """The errors of the graph walk come through."""
    assert (
        error_of(forked_graph(), FIRST, "+1", Command.UPGRADE).code
        is ErrorCode.MULTIPLE_CHILDREN
    )
    assert (
        error_of(line_graph(), THIRD, "+1", Command.UPGRADE).code is ErrorCode.NO_CHILD
    )


@pytest.mark.parametrize("token", ["+1", "-1", "base"])
def test_relative_forms_need_an_active_version(token: str) -> None:
    """With nothing active there is nothing to be relative to."""
    command = Command.UPGRADE if token == "+1" else Command.DOWNGRADE

    error = error_of(line_graph(), None, token, command)

    assert error.code is ErrorCode.NO_ACTIVE
    assert (
        error.message
        == f"'{token}' is relative to the active version, and nothing is active"
    )


@pytest.mark.parametrize(
    ("token", "expected"),
    [(None, SECOND), ("-1", SECOND), ("-2", FIRST), ("base", FIRST)],
)
def test_downgrade_defaults_to_the_parent_and_understands_minus_n_and_base(
    token: str | None, expected: str
) -> None:
    """The default is one step back."""
    assert move(line_graph(), THIRD, token, Command.DOWNGRADE) == Move(expected)


@pytest.mark.parametrize("token", [None, "-1", "-2", "base"])
def test_downgrade_at_or_past_the_root_is_an_error(token: str | None) -> None:
    """E_AT_ROOT whichever way it is asked for."""
    error = error_of(line_graph(), FIRST, token, Command.DOWNGRADE)

    assert (error.code, error.message) == (ErrorCode.AT_ROOT, "already at root")


def test_downgrade_minus_n_past_the_root_is_an_error() -> None:
    """Asking for more steps than there are."""
    assert (
        error_of(line_graph(), SECOND, "-2", Command.DOWNGRADE).code
        is ErrorCode.AT_ROOT
    )


@pytest.mark.parametrize(
    ("token", "command"),
    [
        ("base", Command.UPGRADE),
        ("-1", Command.UPGRADE),
        ("head", Command.DOWNGRADE),
        ("+1", Command.DOWNGRADE),
    ],
)
def test_a_relative_form_in_the_wrong_command_is_just_an_unknown_target(
    token: str, command: Command
) -> None:
    """Only the command's own forms are special."""
    assert (
        error_of(line_graph(), SECOND, token, command).code
        is ErrorCode.VERSION_NOT_FOUND
    )


@pytest.mark.parametrize("command", [Command.UPGRADE, Command.DOWNGRADE])
def test_plain_targets_resolve_by_id_prefix_and_tag(command: Command) -> None:
    """IDs, a .md name, a unique prefix and tags work in both commands."""
    graph = line_graph()
    tags = {"prod": SECOND}

    assert move(graph, SECOND, FIRST, command, tags) == Move(FIRST)
    assert move(graph, SECOND, f"{THIRD}.md", command, tags) == Move(THIRD)
    assert move(graph, SECOND, "20251202", command, tags) == Move(THIRD)
    assert move(graph, FIRST, "prod", command, tags) == Move(SECOND)


def test_an_active_version_that_does_not_exist_is_reported_first() -> None:
    """VERSION naming nothing stops every move."""
    error = error_of(line_graph(), FIFTH, "head", Command.UPGRADE)

    assert error.code is ErrorCode.ACTIVE_MISSING
    assert error.message == f"VERSION names {FIFTH}, which does not exist"


def pair(
    graph: Graph, active: str | None, from_token: str | None, to_token: str | None
) -> tuple[str, str]:
    """Choose a diff pair with no tags."""
    return resolve_diff_pair(graph, {}, active, from_token, to_token)


def test_diff_defaults_to_the_active_version_against_its_parent() -> None:
    """With no options, what is live is compared with what it came from."""
    assert pair(line_graph(), THIRD, None, None) == (SECOND, THIRD)


def test_diff_to_defaults_to_active_and_from_can_be_given() -> None:
    """--from alone compares an older version with the active one."""
    assert pair(line_graph(), THIRD, FIRST, None) == (FIRST, THIRD)


def test_diff_from_defaults_to_the_parent_of_to() -> None:
    """--to alone compares that version with its parent."""
    assert pair(line_graph(), THIRD, None, SECOND) == (FIRST, SECOND)


def test_diff_accepts_ids_prefixes_and_tags_for_both_sides() -> None:
    """Plain targets work on either side."""
    resolved = resolve_diff_pair(
        line_graph(), {"stable": FIRST}, None, "stable", "20251202"
    )

    assert resolved == (FIRST, THIRD)


def test_diff_can_compare_across_branches() -> None:
    """Nothing requires the two to be related."""
    assert pair(forked_graph(), None, THIRD, FOURTH) == (THIRD, FOURTH)


def test_diff_without_to_and_nothing_active_is_an_error() -> None:
    """E_NO_ACTIVE with the flag to pass."""
    with pytest.raises(PromptverseError) as caught:
        pair(line_graph(), None, None, None)

    assert caught.value.code is ErrorCode.NO_ACTIVE
    assert caught.value.hints == ("pass --to VERSION",)


def test_diff_of_the_root_needs_from() -> None:
    """E_NO_PARENT, with the flag to pass."""
    with pytest.raises(PromptverseError) as caught:
        pair(line_graph(), FIRST, None, None)

    assert caught.value.code is ErrorCode.NO_PARENT
    assert caught.value.hints == ("pass --from VERSION",)


def test_diff_of_the_root_works_when_from_is_given() -> None:
    """A root can be compared with any other version."""
    assert pair(line_graph(), FIRST, THIRD, None) == (THIRD, FIRST)


def test_diff_reports_a_parent_that_does_not_exist() -> None:
    """A damaged tree is named, not crashed on."""
    orphan = build_graph([make_version(SECOND, FIRST)])

    with pytest.raises(PromptverseError) as caught:
        pair(orphan, SECOND, None, None)

    assert caught.value.code is ErrorCode.PARENT_MISSING
