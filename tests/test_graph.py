"""Tests for the version tree functions."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.graph import (
    Graph,
    ancestors,
    build_graph,
    children,
    descendants,
    find_cycle,
    follow_children,
    follow_parents,
    heads,
    is_strict_ancestor,
    lowest_common_ancestor,
    reachable_heads,
    roots,
)
from promptverse.model import Version

A = "20250101T000000Z"
B = "20250102T000000Z"
C = "20250103T000000Z"
D = "20250104T000000Z"
E = "20250105T000000Z"
F = "20250106T000000Z"


def version(version_id: str, parent: str | None) -> Version:
    """Build a minimal version with the given parent."""
    return Version(
        id=version_id,
        type="initial" if parent is None else "fix",
        message="m",
        parent=parent,
        body="text\n",
    )


def make_tree() -> Graph:
    """Build the tree used by most tests, with a fork at D.

    A is the root with children B and C. B has child D, and D has children E and F.
    """
    pairs = [(A, None), (E, D), (C, A), (B, A), (F, D), (D, B)]
    return build_graph(version(vid, parent) for vid, parent in pairs)


def test_roots_returns_the_version_without_a_parent() -> None:
    """The root is the only version whose parent is None."""
    assert roots(make_tree()) == [A]


def test_roots_lists_every_root_when_there_are_several() -> None:
    """A broken prompt with two roots reports both, sorted."""
    graph = build_graph([version(B, None), version(A, None)])

    assert roots(graph) == [A, B]


def test_children_are_sorted_by_id_whatever_the_input_order() -> None:
    """Child lists follow ID order, which is chronological."""
    graph = make_tree()

    assert children(graph, A) == (B, C)
    assert children(graph, D) == (E, F)


def test_children_of_a_leaf_is_empty() -> None:
    """A version nobody derives from has no children."""
    assert children(make_tree(), C) == ()


def test_children_of_an_unknown_id_raises() -> None:
    """Asking about a version that is not in the graph is a caller bug."""
    with pytest.raises(KeyError):
        children(make_tree(), "20250199T000000Z")


def test_heads_are_the_versions_without_children_in_id_order() -> None:
    """Each branch tip is a head."""
    assert heads(make_tree()) == [C, E, F]


def test_a_single_version_is_both_root_and_head() -> None:
    """A new prompt has one version that is its own root and tip."""
    graph = build_graph([version(A, None)])

    assert (roots(graph), heads(graph)) == ([A], [A])


def test_a_version_with_a_missing_parent_is_kept_but_linked_to_nothing() -> None:
    """The orphan stays visible as a head instead of crashing the build."""
    graph = build_graph([version(A, None), version(C, B)])

    assert (children(graph, A), heads(graph)) == ((), [A, C])


def test_ancestors_run_from_the_parent_up_to_the_root() -> None:
    """Nearest first, ending at the root."""
    assert ancestors(make_tree(), E) == [D, B, A]


def test_ancestors_of_the_root_is_empty() -> None:
    """The root has nothing above it."""
    assert ancestors(make_tree(), A) == []


def test_ancestors_of_an_unknown_id_raises() -> None:
    """Asking about a version that is not in the graph is a caller bug."""
    with pytest.raises(KeyError):
        ancestors(make_tree(), "20250199T000000Z")


def test_ancestors_stop_at_a_missing_parent() -> None:
    """An orphan has no reachable ancestors."""
    graph = build_graph([version(A, None), version(C, B)])

    assert ancestors(graph, C) == []


def test_ancestors_stop_instead_of_looping_on_a_cycle() -> None:
    """Two versions that name each other as parent end the walk."""
    graph = build_graph([version(A, B), version(B, A)])

    assert ancestors(graph, A) == [B]


def test_descendants_include_every_level_in_id_order() -> None:
    """Children, grandchildren and so on, sorted."""
    assert descendants(make_tree(), A) == [B, C, D, E, F]
    assert descendants(make_tree(), D) == [E, F]


def test_descendants_of_a_leaf_is_empty() -> None:
    """A tip has nothing derived from it."""
    assert descendants(make_tree(), E) == []


def test_descendants_stop_instead_of_looping_on_a_cycle() -> None:
    """A cycle is visited once, and the start version is not its own descendant."""
    graph = build_graph([version(A, B), version(B, A)])

    assert descendants(graph, A) == [B]


@pytest.mark.parametrize(
    ("start", "expected"),
    [(A, [C, E, F]), (B, [E, F]), (D, [E, F]), (C, [C]), (E, [E])],
)
def test_reachable_heads_are_the_tips_below_a_version(
    start: str, expected: list[str]
) -> None:
    """A head leads only to itself, any other version to the heads beneath it."""
    assert reachable_heads(make_tree(), start) == expected


@pytest.mark.parametrize(
    ("ancestor", "version_id", "expected"),
    [(A, E, True), (D, E, True), (E, A, False), (C, E, False), (E, E, False)],
)
def test_is_strict_ancestor_excludes_the_version_itself(
    ancestor: str, version_id: str, expected: bool
) -> None:
    """Only versions above it count, and never the version itself."""
    assert is_strict_ancestor(make_tree(), ancestor, version_id) is expected


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [(E, C, A), (E, F, D), (E, B, B), (A, E, A), (E, E, E), (C, B, A)],
)
def test_lowest_common_ancestor_is_the_nearest_shared_version(
    first: str, second: str, expected: str
) -> None:
    """The fork point, or one of the two when it lies above the other."""
    assert lowest_common_ancestor(make_tree(), first, second) == expected


def test_lowest_common_ancestor_is_none_for_unrelated_roots() -> None:
    """Two separate trees share nothing."""
    graph = build_graph([version(A, None), version(B, None)])

    assert lowest_common_ancestor(graph, A, B) is None


def make_chain() -> Graph:
    """Build a line of versions: A, then B, then D, then E."""
    pairs = [(A, None), (B, A), (D, B), (E, D)]
    return build_graph(version(vid, parent) for vid, parent in pairs)


@pytest.mark.parametrize(("steps", "expected"), [(1, B), (2, D), (3, E)])
def test_follow_children_moves_down_one_link_per_step(
    steps: int, expected: str
) -> None:
    """On a single line, +N lands N versions further down."""
    assert follow_children(make_chain(), A, steps) == expected


def test_follow_children_fails_at_a_head() -> None:
    """A version with no child cannot move down."""
    with pytest.raises(PromptverseError) as caught:
        follow_children(make_tree(), C, 1)

    assert caught.value.code is ErrorCode.NO_CHILD
    assert caught.value.message == f"already at head: {C} has no child"


def test_follow_children_fails_when_it_runs_out_of_versions_part_way() -> None:
    """Asking for more steps than exist stops with E_NO_CHILD at the tip."""
    with pytest.raises(PromptverseError) as caught:
        follow_children(make_chain(), A, 4)

    assert caught.value.message == f"already at head: {E} has no child"


def test_follow_children_refuses_to_pick_between_branches() -> None:
    """Several children raise E_MULTIPLE_CHILDREN and list each one."""
    with pytest.raises(PromptverseError) as caught:
        follow_children(make_tree(), A, 1)

    assert caught.value.code is ErrorCode.MULTIPLE_CHILDREN
    assert caught.value.message == f"{A} has 2 children, so the next step is ambiguous"
    assert caught.value.hints == (f"{B} [fix] m", f"{C} [fix] m")


def test_follow_children_stops_at_a_fork_on_a_later_step() -> None:
    """The fork can be further down than the first step."""
    with pytest.raises(PromptverseError) as caught:
        follow_children(make_tree(), B, 2)

    assert caught.value.message == f"{D} has 2 children, so the next step is ambiguous"


def test_follow_children_rejects_a_step_count_below_one() -> None:
    """Zero or negative steps are a caller bug."""
    with pytest.raises(ValueError, match="at least 1"):
        follow_children(make_chain(), A, 0)


@pytest.mark.parametrize(("steps", "expected"), [(1, D), (2, B), (3, A)])
def test_follow_parents_moves_up_one_link_per_step(steps: int, expected: str) -> None:
    """-N lands N versions above the start."""
    assert follow_parents(make_tree(), E, steps) == expected


@pytest.mark.parametrize(("start", "steps"), [(A, 1), (E, 4), (B, 2)])
def test_follow_parents_fails_past_the_root(start: str, steps: int) -> None:
    """Starting at the root, or asking for too many steps, is E_AT_ROOT."""
    with pytest.raises(PromptverseError) as caught:
        follow_parents(make_tree(), start, steps)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.AT_ROOT,
        "already at root",
    )


def test_follow_parents_rejects_a_step_count_below_one() -> None:
    """Zero or negative steps are a caller bug."""
    with pytest.raises(ValueError, match="at least 1"):
        follow_parents(make_tree(), E, 0)


def test_find_cycle_is_none_for_a_proper_tree() -> None:
    """A tree, even with a fork, has no cycle."""
    assert find_cycle(make_tree()) is None


def test_find_cycle_is_none_when_a_parent_is_missing() -> None:
    """An orphan is a different problem and not a cycle."""
    assert find_cycle(build_graph([version(A, None), version(C, B)])) is None


def test_find_cycle_reports_two_versions_that_name_each_other() -> None:
    """A and B as each other's parent form a cycle."""
    assert find_cycle(build_graph([version(A, B), version(B, A)])) == [A, B]


def test_find_cycle_reports_a_version_that_is_its_own_parent() -> None:
    """The shortest possible cycle."""
    assert find_cycle(build_graph([version(A, A)])) == [A]


def test_find_cycle_leaves_out_versions_that_only_lead_into_it() -> None:
    """A is derived from a cycle, but is not part of it."""
    graph = build_graph([version(A, C), version(C, D), version(D, C)])

    assert find_cycle(graph) == [C, D]
