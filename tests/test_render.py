"""Tests for the text and JSON the read commands print."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from builders import FIRST, SECOND, THIRD, make_state, make_version

from promptverse.graph import build_graph
from promptverse.ids import format_id
from promptverse.model import Version
from promptverse.render import (
    ASCII_GLYPHS,
    BOLD,
    CYAN,
    GREEN,
    RED,
    RESET,
    UNICODE_GLYPHS,
    YELLOW,
    PromptSummary,
    body_diff,
    choose_glyphs,
    colorize,
    config_changes,
    format_id_time,
    format_time,
    heads_to_json,
    list_to_json,
    log_to_json,
    render_diff,
    render_heads,
    render_list,
    render_table,
    render_tag_list,
    render_tree,
    summarize,
    tag_list_to_json,
    tree_order,
    versions_differ,
)

MOMENT = datetime(2025, 11, 30, 19, 2, 34, tzinfo=UTC)


def test_format_time_defaults_to_utc() -> None:
    """Without a zone the time is shown in UTC, to the minute."""
    assert format_time(MOMENT) == "2025-11-30 19:02 UTC"


def test_format_time_converts_other_zones_to_utc() -> None:
    """A moment given in another zone is converted before it is shown."""
    moment = datetime(
        2025, 12, 1, 0, 32, tzinfo=timezone(timedelta(hours=5, minutes=30))
    )

    assert format_time(moment) == "2025-11-30 19:02 UTC"


@pytest.mark.parametrize(
    ("hours", "minutes", "expected"),
    [
        (1, 0, "2025-11-30 20:02 +01:00"),
        (5, 30, "2025-12-01 00:32 +05:30"),
        (-5, 0, "2025-11-30 14:02 -05:00"),
        (0, 0, "2025-11-30 19:02 +00:00"),
    ],
)
def test_format_time_with_a_zone_shows_local_time_and_the_offset(
    hours: int, minutes: int, expected: str
) -> None:
    """The date can change with the zone, and the offset is written with a colon."""
    zone = timezone(timedelta(hours=hours, minutes=minutes))

    assert format_time(MOMENT, zone) == expected


def test_format_id_time_reads_the_time_from_the_id() -> None:
    """A version ID is a UTC timestamp, so its creation time needs no file."""
    assert format_id_time("20251130T190234Z") == "2025-11-30 19:02 UTC"
    assert format_id_time("20251130T190234Z", timezone(timedelta(hours=1))) == (
        "2025-11-30 20:02 +01:00"
    )


FOURTH = "20251203T090000Z"


def forked_tree() -> list[Version]:
    """Build A with children B and D, and C below B."""
    return [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
        make_version(THIRD, SECOND),
        make_version(FOURTH, FIRST, sealed=True),
    ]


def test_tree_order_draws_children_in_id_order_with_branch_glyphs() -> None:
    """Later siblings get a branch, the last child gets a corner, and pipes continue."""
    order = tree_order(build_graph(forked_tree()), UNICODE_GLYPHS)

    assert order == [
        ("", FIRST),
        ("\u251c\u2500\u2500 ", SECOND),
        ("\u2502   \u2514\u2500\u2500 ", THIRD),
        ("\u2514\u2500\u2500 ", FOURTH),
    ]


def test_tree_order_can_draw_with_ascii_glyphs() -> None:
    """The ASCII set uses plus signs and bars."""
    order = tree_order(build_graph(forked_tree()), ASCII_GLYPHS)

    assert [prefix for prefix, _ in order] == ["", "+-- ", "|   +-- ", "+-- "]


def test_tree_order_lists_nothing_for_an_empty_prompt() -> None:
    """No versions means nothing to draw."""
    assert tree_order(build_graph([]), UNICODE_GLYPHS) == []


def test_tree_order_draws_a_version_with_a_missing_parent_as_a_root() -> None:
    """An orphan is still shown, so validate's report can be matched to the tree."""
    graph = build_graph([make_version(FIRST, None), make_version(THIRD, SECOND)])

    assert tree_order(graph, UNICODE_GLYPHS) == [("", FIRST), ("", THIRD)]


def test_tree_order_leaves_out_versions_that_only_form_a_cycle() -> None:
    """A parent loop has no way in, and the loop itself is validate's finding."""
    graph = build_graph([make_version(FIRST, SECOND), make_version(SECOND, FIRST)])

    assert tree_order(graph, UNICODE_GLYPHS) == []


def test_tree_order_handles_a_very_long_chain_without_recursion() -> None:
    """Three thousand versions in a line would overflow a recursive walk."""
    start = datetime(2025, 1, 1, tzinfo=UTC)
    ids = [format_id(start + timedelta(seconds=n)) for n in range(3000)]
    versions = [make_version(ids[0], None)] + [
        make_version(child, parent) for parent, child in zip(ids, ids[1:], strict=False)
    ]

    assert len(tree_order(build_graph(versions), UNICODE_GLYPHS)) == 3000


def test_render_tree_aligns_the_status_column_across_the_tree() -> None:
    """The header comes first, then each version with its status in one column."""
    state = make_state(*forked_tree(), active=SECOND)
    branch, last, pipe = UNICODE_GLYPHS.branch, UNICODE_GLYPHS.last, UNICODE_GLYPHS.pipe
    sealed = "sealed 2025-12-04 16:30 UTC"

    assert render_tree(state) == "\n".join(
        [
            f"onboarding   active: {SECOND}",
            "",
            f"{FIRST}  [initial] a change      {sealed}",
            f"{branch}{SECOND}  [fix] a change      {sealed}  {UNICODE_GLYPHS.active}",
            f"{pipe}{last}{THIRD}  [fix] a change  draft  (head)",
            f"{last}{FOURTH}  [fix] a change      {sealed}  (head)",
        ]
    )


def test_render_tree_says_how_to_activate_when_nothing_is_active() -> None:
    """The header explains what to run."""
    state = make_state(make_version(FIRST, None))

    assert (
        render_tree(state).splitlines()[0]
        == "onboarding   active: none (run: prompt upgrade)"
    )


def test_render_tree_is_only_the_header_for_a_prompt_without_versions() -> None:
    """There is nothing to draw."""
    assert (
        render_tree(make_state()) == "onboarding   active: none (run: prompt upgrade)"
    )


def test_render_tree_shows_sealed_times_in_the_given_zone() -> None:
    """The status column follows the zone, here UTC+01:00."""
    state = make_state(make_version(FIRST, None, sealed=True), active=FIRST)

    rows = render_tree(state, zone=timezone(timedelta(hours=1))).splitlines()

    assert "sealed 2025-12-04 17:30 +01:00" in rows[2]


def test_render_tree_can_draw_with_ascii_glyphs() -> None:
    """The ASCII set replaces the box characters."""
    state = make_state(*forked_tree(), active=SECOND)

    rows = render_tree(state, glyphs=ASCII_GLYPHS).splitlines()

    assert [row[:4] for row in rows[3:]] == ["+-- ", "|   ", "+-- "]


def test_render_tree_marks_heads_tags_and_the_active_version() -> None:
    """Each marker sits after the status, in the order head, tag, active."""
    state = make_state(
        *forked_tree(), active=SECOND, tags={"prod": SECOND, "stale": FOURTH}
    )

    rows = render_tree(state).splitlines()[2:]

    assert rows[0].endswith("sealed 2025-12-04 16:30 UTC")
    assert rows[1].endswith("sealed 2025-12-04 16:30 UTC  (tag: prod) \u25c0 active")
    assert rows[2].endswith("draft  (head)")
    assert rows[3].endswith("sealed 2025-12-04 16:30 UTC  (head) (tag: stale)")


def test_render_tree_lists_several_tags_of_one_version_in_alphabetical_order() -> None:
    """Tags are joined with a comma and sorted."""
    state = make_state(
        make_version(FIRST, None, sealed=True), tags={"zeta": FIRST, "alpha": FIRST}
    )

    assert render_tree(state).splitlines()[2].endswith("(head) (tag: alpha, zeta)")


def test_render_tree_marks_the_active_version_with_the_ascii_arrow() -> None:
    """The ASCII glyph set has its own marker."""
    state = make_state(make_version(FIRST, None, sealed=True), active=FIRST)

    assert (
        render_tree(state, glyphs=ASCII_GLYPHS)
        .splitlines()[2]
        .endswith("(head) <- active")
    )


def test_render_tree_marks_every_head_of_a_forked_tree() -> None:
    """Both branch tips are heads, and inner versions are not."""
    state = make_state(*forked_tree())

    marked = [row for row in render_tree(state).splitlines()[2:] if "(head)" in row]

    assert [THIRD in row or FOURTH in row for row in marked] == [True, True]


def test_render_tree_long_adds_the_creation_time_and_the_file_path() -> None:
    """--long appends the time from the ID and the path of the version file."""
    state = make_state(make_version(FIRST, None, sealed=True), active=FIRST)

    row = render_tree(state, long=True, base=Path("/project/prompts")).splitlines()[2]

    created = "created 2025-11-30 19:02 UTC"
    assert row.endswith(
        f"(head) {UNICODE_GLYPHS.active}  {created}  onboarding/{FIRST}.md"
    )


def test_render_tree_long_shows_the_creation_time_in_the_given_zone() -> None:
    """The zone applies to the creation time as well as the sealed time."""
    state = make_state(make_version(FIRST, None, sealed=True))

    row = render_tree(state, timezone(timedelta(hours=1)), long=True).splitlines()[2]

    assert "created 2025-11-30 20:02 +01:00" in row


def test_render_tree_long_uses_the_prompts_folder_as_the_default_base() -> None:
    """Without a base, paths start at the prompt directory name."""
    state = make_state(make_version(FIRST, None))

    assert (
        render_tree(state, long=True).splitlines()[2].endswith(f"onboarding/{FIRST}.md")
    )


def test_render_tree_without_long_has_no_details() -> None:
    """The default output stays short."""
    state = make_state(make_version(FIRST, None))

    assert "created" not in render_tree(state)


@pytest.mark.parametrize("encoding", ["utf-8", "UTF-8", "utf8", "UTF8", "Utf_8"])
def test_choose_glyphs_uses_unicode_when_stdout_is_utf8(encoding: str) -> None:
    """Every spelling of UTF-8 counts."""
    assert choose_glyphs(False, encoding) is UNICODE_GLYPHS


@pytest.mark.parametrize(
    "encoding", ["ascii", "latin-1", "cp1252", "utf-16", "not-a-codec", "", None]
)
def test_choose_glyphs_falls_back_to_ascii_for_other_or_unknown_encodings(
    encoding: str | None,
) -> None:
    """Anything that is not UTF-8, including a missing or unknown encoding, is ASCII."""
    assert choose_glyphs(False, encoding) is ASCII_GLYPHS


def test_choose_glyphs_honors_the_ascii_flag_on_a_utf8_terminal() -> None:
    """--ascii wins over a UTF-8 stdout."""
    assert choose_glyphs(True, "utf-8") is ASCII_GLYPHS


def test_log_to_json_describes_every_version_in_id_order() -> None:
    """Each entry carries the facts the text tree shows, in machine form."""
    state = make_state(*forked_tree(), active=SECOND, tags={"prod": SECOND})

    document = log_to_json(state)

    assert (document["name"], document["active"]) == ("onboarding", SECOND)
    assert document["versions"] == [
        {
            "id": FIRST,
            "parent": None,
            "type": "initial",
            "message": "a change",
            "sealed": True,
            "sealed_at": "20251204T163000Z",
            "tags": [],
            "is_head": False,
            "is_active": False,
            "children": [SECOND, FOURTH],
        },
        {
            "id": SECOND,
            "parent": FIRST,
            "type": "fix",
            "message": "a change",
            "sealed": True,
            "sealed_at": "20251204T163000Z",
            "tags": ["prod"],
            "is_head": False,
            "is_active": True,
            "children": [THIRD],
        },
        {
            "id": THIRD,
            "parent": SECOND,
            "type": "fix",
            "message": "a change",
            "sealed": False,
            "sealed_at": None,
            "tags": [],
            "is_head": True,
            "is_active": False,
            "children": [],
        },
        {
            "id": FOURTH,
            "parent": FIRST,
            "type": "fix",
            "message": "a change",
            "sealed": True,
            "sealed_at": "20251204T163000Z",
            "tags": [],
            "is_head": True,
            "is_active": False,
            "children": [],
        },
    ]


def test_log_to_json_has_a_null_active_and_no_versions_for_an_empty_prompt() -> None:
    """Nothing active shows as null, and an empty prompt has an empty list."""
    assert log_to_json(make_state()) == {
        "name": "onboarding",
        "active": None,
        "versions": [],
    }


def test_log_to_json_lists_several_tags_of_one_version_sorted() -> None:
    """Tags are sorted like in the text log."""
    state = make_state(make_version(FIRST, None), tags={"zeta": FIRST, "alpha": FIRST})

    versions = log_to_json(state)["versions"]

    assert isinstance(versions, list)
    assert versions[0]["tags"] == ["alpha", "zeta"]


def test_summarize_counts_versions_drafts_and_heads() -> None:
    """A forked tree with one draft has two heads, one of them the draft."""
    state = make_state(*forked_tree(), active=SECOND)

    assert summarize(state) == PromptSummary(
        name="onboarding", active=SECOND, versions=4, drafts=1, heads=2, updated=FOURTH
    )


def test_summarize_an_empty_prompt_has_no_newest_version() -> None:
    """Nothing loaded means zero counts and no update time."""
    assert summarize(make_state()) == PromptSummary("onboarding", None, 0, 0, 0, None)


def test_summarize_takes_updated_from_the_largest_id_not_the_last_parsed() -> None:
    """The newest ID wins whatever order the versions came in."""
    state = make_state(make_version(THIRD, None), make_version(FIRST, THIRD))

    assert summarize(state).updated == THIRD


def test_render_table_pads_columns_and_trims_trailing_spaces() -> None:
    """Cells line up, and the last column leaves no trailing blanks."""
    table = render_table(["NAME", "N"], [["alpha", "1"], ["b", "22"]])

    assert table == "NAME   N\nalpha  1\nb      22"


def test_render_table_aligns_chosen_columns_to_the_right() -> None:
    """Numbers line up on their last digit."""
    table = render_table(["NAME", "COUNT"], [["a", "5"], ["b", "120"]], right={1})

    assert table == "NAME  COUNT\na         5\nb       120"


def summaries() -> list[PromptSummary]:
    """Build two summaries, deliberately not in name order."""
    return [
        PromptSummary("support", None, 1, 1, 1, FIRST),
        PromptSummary("onboarding", SECOND, 12, 2, 3, THIRD),
    ]


def table_row(
    name: str, active: str, versions: str, drafts: str, heads: str, updated: str
) -> str:
    """Lay out one list row with the widths the two sample prompts need."""
    return (
        f"{name:<10}  {active:<16}  {versions:>8}  {drafts:>6}  {heads:>5}  {updated}"
    )


def test_render_list_sorts_by_name_and_aligns_numbers() -> None:
    """The columns are padded to the widest cell, and the numbers sit on the right."""
    expected = [
        table_row("NAME", "ACTIVE", "VERSIONS", "DRAFTS", "HEADS", "UPDATED"),
        table_row("onboarding", SECOND, "12", "2", "3", "2025-12-02 14:00 UTC"),
        table_row("support", "none", "1", "1", "1", "2025-11-30 19:02 UTC"),
    ]

    assert render_list(summaries()) == "\n".join(expected)


def test_render_list_shows_a_dash_for_a_prompt_without_versions() -> None:
    """An empty prompt has no update time."""
    row = render_list([PromptSummary("empty", None, 0, 0, 0, None)]).splitlines()[1]

    assert row.split() == ["empty", "none", "0", "0", "0", "-"]


def test_render_list_shows_update_times_in_the_given_zone() -> None:
    """--local applies to the UPDATED column."""
    row = render_list(summaries(), timezone(timedelta(hours=1))).splitlines()[1]

    assert row.endswith("2025-12-02 15:00 +01:00")


def test_render_list_tells_the_user_how_to_add_a_prompt_when_there_are_none() -> None:
    """An empty project gets a hint, not an empty table."""
    assert render_list([]) == "No prompts yet. Run: prompt add --name NAME"


def test_list_to_json_sorts_by_name_and_keeps_the_updated_id() -> None:
    """The JSON mirrors the table, with the raw version ID in place of a time."""
    assert list_to_json(summaries()) == [
        {
            "name": "onboarding",
            "active": SECOND,
            "versions": 12,
            "drafts": 2,
            "heads": 3,
            "updated": THIRD,
        },
        {
            "name": "support",
            "active": None,
            "versions": 1,
            "drafts": 1,
            "heads": 1,
            "updated": FIRST,
        },
    ]


def test_list_to_json_is_an_empty_array_without_prompts() -> None:
    """No prompts is an empty list."""
    assert list_to_json([]) == []


def test_render_heads_lists_branch_tips_with_status_and_the_active_marker() -> None:
    """The draft and the sealed tip both show, and the active one is marked."""
    state = make_state(*forked_tree(), active=FOURTH)

    assert render_heads(state) == "\n".join(
        [
            f"{THIRD}  [fix] a change  draft",
            f"{FOURTH}  [fix] a change  sealed (active)",
        ]
    )


def test_render_heads_lines_up_the_status_column() -> None:
    """A longer message on one tip pushes the status of the other along."""
    wordy = replace(make_version(THIRD, FIRST), message="a much longer message")
    state = make_state(
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, sealed=True),
        wordy,
    )

    first, second = render_heads(state).splitlines()

    assert first.index("sealed") == second.index("draft")


def test_render_heads_is_one_line_for_a_single_version_prompt() -> None:
    """A new prompt has its root as the only head."""
    assert render_heads(make_state(make_version(FIRST, None))) == (
        f"{FIRST}  [initial] a change  draft"
    )


def test_render_heads_says_so_when_there_are_no_versions() -> None:
    """An empty prompt has no tips."""
    assert render_heads(make_state()) == "No versions."


def test_heads_to_json_describes_each_tip() -> None:
    """The JSON carries the same facts as the lines."""
    state = make_state(*forked_tree(), active=FOURTH)

    assert heads_to_json(state) == [
        {
            "id": THIRD,
            "type": "fix",
            "message": "a change",
            "sealed": False,
            "sealed_at": None,
            "active": False,
        },
        {
            "id": FOURTH,
            "type": "fix",
            "message": "a change",
            "sealed": True,
            "sealed_at": "20251204T163000Z",
            "active": True,
        },
    ]


def test_render_tag_list_shows_tag_version_type_and_message_sorted_by_tag() -> None:
    """Tags are aligned, and each line says what its version is."""
    state = make_state(*forked_tree(), tags={"production": SECOND, "qa": FOURTH})

    assert render_tag_list(state) == "\n".join(
        [
            f"production  {SECOND}  [fix] a change",
            f"qa          {FOURTH}  [fix] a change",
        ]
    )


def test_render_tag_list_flags_a_tag_whose_version_is_missing() -> None:
    """A stale tag is shown, not hidden."""
    state = make_state(make_version(FIRST, None), tags={"old": SECOND})

    assert render_tag_list(state) == f"old  {SECOND}  (version missing)"


def test_render_tag_list_says_so_when_there_are_no_tags() -> None:
    """An untagged prompt has nothing to list."""
    assert render_tag_list(make_state(make_version(FIRST, None))) == "No tags."


def test_tag_list_to_json_is_sorted_by_tag() -> None:
    """The JSON has the tag and the version it points at."""
    state = make_state(make_version(FIRST, None), tags={"zeta": FIRST, "alpha": SECOND})

    assert tag_list_to_json(state) == [
        {"tag": "alpha", "version": SECOND},
        {"tag": "zeta", "version": FIRST},
    ]


def test_tag_list_to_json_is_empty_without_tags() -> None:
    """No tags is an empty array."""
    assert tag_list_to_json(make_state()) == []


def versions_with_bodies(old_body: str, new_body: str) -> tuple[Version, Version]:
    """Build two versions that differ only in their bodies."""
    old = make_version(FIRST, None, body=old_body)
    return old, make_version(SECOND, FIRST, body=new_body)


def test_body_diff_is_empty_for_equal_bodies() -> None:
    """Nothing differs, so there are no lines."""
    old, new = versions_with_bodies("same\n", "same\n")

    assert body_diff(old, new) == []


def test_body_diff_shows_a_unified_diff_with_the_version_ids_as_labels() -> None:
    """The labels are a/<id> and b/<id>, and the changed line has both signs."""
    old, new = versions_with_bodies("one\ntwo\nthree\n", "one\n2\nthree\n")

    assert body_diff(old, new) == [
        f"--- a/{FIRST}",
        f"+++ b/{SECOND}",
        "@@ -1,3 +1,3 @@",
        " one",
        "-two",
        "+2",
        " three",
    ]


def test_body_diff_keeps_three_lines_of_context() -> None:
    """A change in a long body shows three lines either side, and no more."""
    lines = [f"line {n}" for n in range(1, 11)]
    old_body = "\n".join(lines) + "\n"
    new_body = old_body.replace("line 5\n", "changed\n")

    shown = body_diff(*versions_with_bodies(old_body, new_body))

    assert shown[2:] == [
        "@@ -2,7 +2,7 @@",
        " line 2",
        " line 3",
        " line 4",
        "-line 5",
        "+changed",
        " line 6",
        " line 7",
        " line 8",
    ]


def test_body_diff_flags_a_missing_final_newline_like_git() -> None:
    """A body without a trailing newline gets the marker after its last line."""
    shown = body_diff(*versions_with_bodies("text\n", "text"))

    assert shown[2:] == [
        "@@ -1 +1 @@",
        "-text",
        "+text",
        "\\ No newline at end of file",
    ]


def test_body_diff_does_not_split_lines_on_form_feeds() -> None:
    """Only a line feed ends a line, so a form feed inside a line stays inside it."""
    shown = body_diff(*versions_with_bodies("a\x0cb\n", "a\x0cc\n"))

    assert shown[3:] == ["-a\x0cb", "+a\x0cc"]


def test_config_changes_lists_changed_added_and_removed_keys_sorted_by_key() -> None:
    """Each kind of change has its own sign."""
    old = {"temperature": 0.2, "seed": 1, "model": "gpt-4o"}
    new = {"temperature": 0.4, "max_tokens": 1024, "model": "gpt-4o"}

    assert config_changes(old, new) == [
        "+ max_tokens: 1024",
        "- seed: 1",
        "~ temperature: 0.2 -> 0.4",
    ]


def test_config_changes_writes_values_as_json() -> None:
    """Strings are quoted and lists keep their shape."""
    old = {"model": "gpt-4o", "stop": ["a"]}
    new = {"model": "gpt-4o-mini", "stop": ["a", "b"]}

    assert config_changes(old, new) == [
        '~ model: "gpt-4o" -> "gpt-4o-mini"',
        '~ stop: ["a"] -> ["a", "b"]',
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (None, None),
        (None, {}),
        ({}, None),
        ({"a": 1}, {"a": 1}),
        ({"a": 1, "b": 2}, {"b": 2, "a": 1}),
    ],
)
def test_config_changes_is_empty_when_nothing_changed(
    old: dict[str, object] | None, new: dict[str, object] | None
) -> None:
    """Missing and empty configs are the same, and key order does not matter."""
    assert config_changes(old, new) == []


def test_config_changes_tells_apart_values_that_python_treats_as_equal() -> None:
    """1, 1.0 and true hash differently, so they are different changes."""
    assert config_changes({"a": 1}, {"a": True}) == ["~ a: 1 -> true"]
    assert config_changes({"a": 1}, {"a": 1.0}) == ["~ a: 1 -> 1.0"]


@pytest.mark.parametrize(
    ("line", "color"),
    [
        ("+added", GREEN),
        ("-removed", RED),
        ("@@ -1 +1 @@", CYAN),
        ("~ temperature: 0.2 -> 0.4", YELLOW),
        ("+ max_tokens: 1024", GREEN),
        ("- seed: 1", RED),
    ],
)
def test_colorize_wraps_changed_lines_in_their_color(line: str, color: str) -> None:
    """Additions are green, removals red, hunks cyan and changed keys yellow."""
    assert colorize(line) == f"{color}{line}{RESET}"


@pytest.mark.parametrize("line", ["--- a/x", "+++ b/y"])
def test_colorize_makes_the_file_headers_bold_not_red_or_green(line: str) -> None:
    """The two header lines start like a removal and an addition but are not."""
    assert colorize(line) == f"{BOLD}{line}{RESET}"


@pytest.mark.parametrize(
    "line", [" context", "", "\\ No newline at end of file", "from: x"]
)
def test_colorize_leaves_context_and_other_lines_alone(line: str) -> None:
    """Only lines that carry a change are colored."""
    assert colorize(line) == line


def test_versions_differ_is_false_for_the_same_body_and_config() -> None:
    """Message and ID do not count, only body and config."""
    old = make_version(FIRST, None, config={"a": 1})
    new = replace(make_version(SECOND, FIRST, config={"a": 1}), message="other")

    assert versions_differ(old, new) is False


def test_versions_differ_is_true_for_a_changed_body_or_config() -> None:
    """Either one is enough."""
    base = make_version(FIRST, None, config={"a": 1})

    assert versions_differ(
        base, make_version(SECOND, FIRST, body="x\n", config={"a": 1})
    )
    assert versions_differ(base, make_version(SECOND, FIRST, config={"a": 2}))


BASE_BODY = "one\ntwo\n"
BASE_CONFIG = {"temperature": 0.2}


def two_versions(
    body: str = BASE_BODY, config: Mapping[str, object] = BASE_CONFIG
) -> tuple[Version, Version]:
    """Build a parent and a child that carry the given body and config."""
    old = make_version(FIRST, None, body=BASE_BODY, config=BASE_CONFIG)
    return old, make_version(SECOND, FIRST, body=body, config=config)


def test_render_diff_shows_headers_the_body_diff_and_the_config_block() -> None:
    """Sections are separated by blank lines."""
    old, new = two_versions(body="one\n2\n", config={"temperature": 0.4})

    assert render_diff(old, new) == "\n".join(
        [
            f"from: {FIRST} [initial] a change",
            f"to: {SECOND} [fix] a change",
            "",
            f"--- a/{FIRST}",
            f"+++ b/{SECOND}",
            "@@ -1,2 +1,2 @@",
            " one",
            "-two",
            "+2",
            "",
            "~ temperature: 0.2 -> 0.4",
        ]
    )


def test_render_diff_shows_only_the_config_block_when_the_bodies_match() -> None:
    """No empty diff section is printed."""
    old, new = two_versions(config={"temperature": 0.4})

    assert render_diff(old, new).splitlines()[2:] == ["", "~ temperature: 0.2 -> 0.4"]


def test_render_diff_says_no_differences_when_nothing_changed() -> None:
    """The two headers stay, followed by the plain statement."""
    old, new = two_versions()

    assert render_diff(old, new) == "\n".join(
        [
            f"from: {FIRST} [initial] a change",
            f"to: {SECOND} [fix] a change",
            "",
            "No differences.",
        ]
    )


def test_render_diff_can_color_the_diff_but_not_the_headers() -> None:
    """With color on, change lines are wrapped and the from and to lines are not."""
    old, new = two_versions(body="one\n2\n")

    lines = render_diff(old, new, color=True).splitlines()

    assert lines[0].startswith("from: ")
    assert f"{RED}-two{RESET}" in lines
    assert f"{GREEN}+2{RESET}" in lines


def test_render_diff_without_color_has_no_escape_codes() -> None:
    """Plain output is safe to pipe into other tools."""
    old, new = two_versions(body="one\n2\n", config={"temperature": 0.4})

    assert "\x1b" not in render_diff(old, new)
