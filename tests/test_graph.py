"""Tests for the version tree functions."""

import pytest

from promptverse.graph import (
    Graph,
    ancestors,
    build_graph,
    children,
    descendants,
    heads,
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
