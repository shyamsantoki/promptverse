"""Tests for the git style graph of the log."""

from builders import FIRST, SECOND, THIRD, make_state, make_version

from promptverse.model import Version
from promptverse.render import render_graph

FOURTH = "20251203T090000Z"
SEALED = "sealed 2025-12-04 16:30 UTC"


def forked_tree() -> list[Version]:
    """Build A with children B and D, and C below B."""
    return [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
        make_version(THIRD, SECOND),
        make_version(FOURTH, FIRST, sealed=True),
    ]


def test_the_graph_lists_versions_newest_first_with_rails_and_markers() -> None:
    """The fork opens a second rail and joins before the root."""
    state = make_state(*forked_tree(), active=SECOND)

    assert render_graph(state) == "\n".join(
        [
            f"onboarding   active: {SECOND}",
            "",
            f"*    {FOURTH} (head) [fix] a change",
            f"| *  {THIRD} (head) [fix] a change",
            f"| *  {SECOND} (active) [fix] a change",
            "|/",
            f"*    {FIRST} [initial] a change",
        ]
    )


def test_a_version_can_be_active_and_a_head_at_once() -> None:
    """Markers come in the order active, head, tags."""
    state = make_state(make_version(FIRST, None, sealed=True), active=FIRST)

    assert render_graph(state).splitlines()[2] == (
        f"*  {FIRST} (active, head) [initial] a change"
    )


def test_every_tag_of_a_version_is_named_in_alphabetical_order() -> None:
    """Each tag keeps its own tag: prefix, as git does."""
    state = make_state(
        make_version(FIRST, None, sealed=True), tags={"zeta": FIRST, "alpha": FIRST}
    )

    assert render_graph(state).splitlines()[2] == (
        f"*  {FIRST} (head, tag: alpha, tag: zeta) [initial] a change"
    )


def test_the_graph_says_how_to_activate_when_nothing_is_active() -> None:
    """The header carries the hint."""
    state = make_state(make_version(FIRST, None, sealed=True))

    assert render_graph(state).splitlines()[0] == (
        "onboarding   active: none (run: prompt upgrade)"
    )


def test_a_prompt_without_versions_is_only_the_header() -> None:
    """Nothing to draw."""
    assert (
        render_graph(make_state()) == "onboarding   active: none (run: prompt upgrade)"
    )
