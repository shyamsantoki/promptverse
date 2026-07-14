"""Tests for the git style graph of the log."""

from datetime import timedelta, timezone
from pathlib import Path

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


def test_long_adds_the_state_the_creation_time_and_the_file_path() -> None:
    """A sealed version shows its seal time, a draft just says draft."""
    state = make_state(*forked_tree(), active=SECOND)

    rows = render_graph(state, long=True, base=Path("/project/prompts")).splitlines()

    assert rows[2].endswith(
        f"{SEALED}  created 2025-12-03 09:00 UTC  onboarding/{FOURTH}.md"
    )
    assert "draft  created 2025-12-02 14:00 UTC" in rows[3]
    assert rows[-1].endswith(f"onboarding/{FIRST}.md")


def test_long_leaves_the_join_lines_alone() -> None:
    """A join carries rails only, whatever is added to the version lines."""
    state = make_state(*forked_tree(), active=SECOND)

    assert "|/" in render_graph(state, long=True).splitlines()


def test_long_shows_the_creation_time_in_the_given_zone() -> None:
    """The zone applies to the created time as well."""
    state = make_state(make_version(FIRST, None, sealed=True))

    row = render_graph(state, timezone(timedelta(hours=1)), long=True).splitlines()[2]

    assert "created 2025-11-30 20:02 +01:00" in row
