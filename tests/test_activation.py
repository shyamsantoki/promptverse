"""Tests for moving the VERSION pointer."""

import pytest
from builders import FIRST, SECOND, THIRD, make_version

from promptverse.activation import Command, check_direction
from promptverse.graph import Graph, build_graph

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
