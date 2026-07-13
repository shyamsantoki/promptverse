"""Tests for the git style layout of the version graph."""

from datetime import UTC, datetime, timedelta

import pytest
from builders import make_version

from promptverse.graph import build_graph
from promptverse.graphlog import join_line, newest_first, node_line
from promptverse.ids import format_id

A = "20250101T000000Z"
B = "20250102T000000Z"
C = "20250103T000000Z"
D = "20250104T000000Z"


def test_a_chain_is_listed_newest_first() -> None:
    """The tip comes first and the root last."""
    graph = build_graph([make_version(A, None), make_version(B, A), make_version(C, B)])

    assert newest_first(graph) == [C, B, A]


def test_branches_are_interleaved_by_id_but_a_parent_waits_for_all_its_children() -> (
    None
):
    """The root has two children, and it is listed only after both of them."""
    graph = build_graph(
        [
            make_version(A, None),
            make_version(B, A),
            make_version(C, A),
            make_version(D, B),
        ]
    )

    assert newest_first(graph) == [D, C, B, A]


def test_a_child_with_an_older_id_than_its_parent_still_comes_first() -> None:
    """A wrong clock must not put a parent above its own child."""
    graph = build_graph([make_version(B, None), make_version(A, B)])

    assert newest_first(graph) == [A, B]


def test_a_version_with_a_missing_parent_is_drawn_as_a_top() -> None:
    """The orphan is still shown, so validate's report matches the picture."""
    graph = build_graph([make_version(A, None), make_version(C, B)])

    assert newest_first(graph) == [C, A]


def test_versions_that_only_form_a_cycle_are_left_out() -> None:
    """A parent loop has no way in, and the loop is validate's finding."""
    graph = build_graph([make_version(A, B), make_version(B, A)])

    assert newest_first(graph) == []


def test_an_empty_prompt_lists_nothing() -> None:
    """No versions, no rows."""
    assert newest_first(build_graph([])) == []


def test_a_very_long_chain_is_listed_without_recursion() -> None:
    """Three thousand versions in a line would overflow a recursive walk."""
    start = datetime(2025, 1, 1, tzinfo=UTC)
    ids = [format_id(start + timedelta(seconds=n)) for n in range(3000)]
    versions = [make_version(ids[0], None)] + [
        make_version(child, parent) for parent, child in zip(ids, ids[1:], strict=False)
    ]

    assert newest_first(build_graph(versions)) == ids[::-1]


@pytest.mark.parametrize(
    ("rails", "column", "expected"),
    [
        ([A], 0, "*"),
        ([A, B], 0, "* |"),
        ([A, B], 1, "| *"),
        ([A, None, B], 2, "|   *"),
        ([None, B], 1, "  *"),
    ],
)
def test_a_node_line_has_a_rail_in_every_other_busy_column(
    rails: list[str | None], column: int, expected: str
) -> None:
    """Free columns are blank and trailing spaces are cut."""
    assert node_line(rails, column) == expected


@pytest.mark.parametrize(
    ("rails", "keep", "merging", "expected"),
    [
        ([A, A], 0, 1, "|/"),
        ([A, B, A], 0, 2, "|_|/"),
        ([B, A, A], 1, 2, "| |/"),
        ([A, B, C, A], 0, 3, "|_|_|/"),
        ([A, None, A], 0, 2, "|__/"),
        ([A, A, B], 0, 1, "|/  |"),
    ],
)
def test_a_join_line_carries_the_right_rail_under_the_ones_it_crosses(
    rails: list[str | None], keep: int, merging: int, expected: str
) -> None:
    """The slash comes right before the merging column, other rails stay."""
    assert join_line(rails, keep, merging) == expected
