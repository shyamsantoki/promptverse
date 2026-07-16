"""Tests for the commands that only read."""

import json
from dataclasses import replace
from datetime import timedelta, timezone
from pathlib import Path

from builders import (
    FIRST,
    SECOND,
    make_environment,
    make_project,
    make_version,
    run_cli,
    setup_bot,
    write_prompt,
)
from click.testing import CliRunner

from promptverse.cli import main


def two_prompts(tmp_path: Path) -> Path:
    """Create a project with prompts zeta (all sealed, active) and alpha (one draft)."""
    project = make_project(tmp_path)
    write_prompt(
        project / "prompts",
        "zeta",
        [
            make_version(FIRST, None, sealed=True),
            make_version(SECOND, FIRST, sealed=True),
        ],
        active=SECOND,
    )
    write_prompt(
        project / "prompts", "alpha", [make_version(FIRST, None, body="Draft\n")]
    )
    return project


def test_list_shows_a_table_sorted_by_name(tmp_path: Path) -> None:
    """Counts, the active version and the newest ID per prompt."""
    project = two_prompts(tmp_path)

    result = run_cli(project, "list")

    assert (result.exit_code, result.stderr) == (0, "")
    lines = result.stdout.splitlines()
    assert lines[0].split() == [
        "NAME",
        "ACTIVE",
        "VERSIONS",
        "DRAFTS",
        "HEADS",
        "UPDATED",
    ]
    assert lines[1].split()[:5] == ["alpha", "none", "1", "1", "1"]
    assert lines[2].split()[:5] == ["zeta", SECOND, "2", "0", "1"]
    assert lines[2].endswith("2025-12-01 10:15 UTC")


def test_list_says_how_to_add_a_prompt_when_there_are_none(tmp_path: Path) -> None:
    """An empty project gets a hint and exit 0."""
    result = run_cli(make_project(tmp_path), "list")

    assert (result.exit_code, result.stdout) == (
        0,
        "No prompts yet. Run: prompt add --name NAME\n",
    )


def test_list_json_is_an_array_with_only_json_on_stdout(tmp_path: Path) -> None:
    """The ID is raw, not a formatted time."""
    result = run_cli(two_prompts(tmp_path), "list", "--json")

    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {
            "name": "alpha",
            "active": None,
            "versions": 1,
            "drafts": 1,
            "heads": 1,
            "updated": FIRST,
        },
        {
            "name": "zeta",
            "active": SECOND,
            "versions": 2,
            "drafts": 0,
            "heads": 1,
            "updated": SECOND,
        },
    ]


def test_list_json_is_an_empty_array_for_an_empty_project(tmp_path: Path) -> None:
    """No prompts is still valid JSON."""
    result = run_cli(make_project(tmp_path), "list", "--json")

    assert json.loads(result.stdout) == []


def test_list_shows_times_in_the_local_zone(tmp_path: Path) -> None:
    """--local applies the environment's zone to the UPDATED column."""
    project = two_prompts(tmp_path)
    env = replace(make_environment(project), zone=timezone(timedelta(hours=2)))

    result = CliRunner().invoke(main, ["list", "--local"], obj=env)

    assert result.stdout.splitlines()[2].endswith("2025-12-01 12:15 +02:00")


def test_list_warns_about_an_unreadable_file_but_still_lists(tmp_path: Path) -> None:
    """A damaged prompt is still listed, and stderr names the skipped file."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hi\n", sealed=True)])
    (project / "prompts" / "bot" / f"{SECOND}.md").write_text("no front matter")

    result = run_cli(project, "list")

    assert result.exit_code == 0
    assert result.stderr.startswith(f"warning: could not read bot/{SECOND}.md: ")
    assert result.stdout.splitlines()[1].split()[:5] == ["bot", "none", "1", "0", "1"]


def test_list_without_a_project_suggests_init(tmp_path: Path) -> None:
    """E_NO_CONFIG."""
    result = run_cli(tmp_path, "list")

    assert result.exit_code == 1
    assert "error[E_NO_CONFIG]" in result.stderr


def test_current_prints_only_the_active_id(tmp_path: Path) -> None:
    """A script can use stdout as it is."""
    project = two_prompts(tmp_path)

    result = run_cli(project, "current", "--name", "zeta")

    assert (result.exit_code, result.stdout, result.stderr) == (0, f"{SECOND}\n", "")


def test_current_with_nothing_active_prints_nothing_on_stdout_and_exits_1(
    tmp_path: Path,
) -> None:
    """The message is on stderr, so scripts can test the exit code."""
    project = two_prompts(tmp_path)

    result = run_cli(project, "current", "--name", "alpha")

    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr == "no active version\n"


def test_current_json_has_the_name_and_version(tmp_path: Path) -> None:
    """The success shape from the spec."""
    result = run_cli(two_prompts(tmp_path), "current", "--name", "zeta", "--json")

    assert json.loads(result.stdout) == {"name": "zeta", "version": SECOND}


def test_current_json_with_nothing_active_leaves_stdout_empty(tmp_path: Path) -> None:
    """On failure there is no JSON at all."""
    result = run_cli(two_prompts(tmp_path), "current", "--name", "alpha", "--json")

    assert (result.exit_code, result.stdout) == (1, "")


def test_current_needs_a_name_when_there_are_several_prompts(tmp_path: Path) -> None:
    """E_NAME_REQUIRED lists the names."""
    result = run_cli(two_prompts(tmp_path), "current")

    assert result.exit_code == 1
    assert "error[E_NAME_REQUIRED]" in result.stderr
    assert "hint: prompts: alpha, zeta" in result.stderr


def test_current_uses_the_only_prompt_on_a_terminal(tmp_path: Path) -> None:
    """The choice is announced on stderr and stdout stays the ID."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, sealed=True)], active=FIRST
    )

    result = run_cli(project, "current", interactive=True)

    assert (result.stdout, result.stderr) == (f"{FIRST}\n", "Using prompt 'bot'\n")


def forked(tmp_path: Path) -> Path:
    """Create a prompt whose root has a sealed child and a draft child."""
    versions = [
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, body="Two\n", sealed=True),
        make_version("20251203T090000Z", FIRST, body="Three\n"),
    ]
    return setup_bot(tmp_path, versions, active=SECOND)


def test_heads_lists_each_branch_tip_with_its_status(tmp_path: Path) -> None:
    """The active tip is marked, the draft is flagged."""
    result = run_cli(forked(tmp_path), "heads", "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == (
        f"{SECOND}  [fix] a change  sealed (active)\n"
        "20251203T090000Z  [fix] a change  draft\n"
    )


def test_heads_json_describes_each_tip(tmp_path: Path) -> None:
    """The array from the spec."""
    result = run_cli(forked(tmp_path), "heads", "--name", "bot", "--json")

    assert [
        (item["id"], item["sealed"], item["active"])
        for item in json.loads(result.stdout)
    ] == [
        (SECOND, True, True),
        ("20251203T090000Z", False, False),
    ]


def test_heads_of_a_prompt_with_no_versions_says_so(tmp_path: Path) -> None:
    """An empty prompt has no tips."""
    project = make_project(tmp_path)
    (project / "prompts" / "empty").mkdir()

    result = run_cli(project, "heads", "--name", "empty")

    assert result.stdout == "No versions.\n"


def test_log_draws_the_graph_with_markers(tmp_path: Path) -> None:
    """Header, a blank line, then the newest version first with its rails."""
    project = forked(tmp_path)
    write = project / "prompts" / "bot" / "TAGS"
    write.write_text(f"prod {SECOND}\n")

    result = run_cli(project, "log", "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout.splitlines() == [
        f"bot   active: {SECOND}",
        "",
        "*    20251203T090000Z (head) [fix] a change",
        f"| *  {SECOND} (active, head, tag: prod) [fix] a change",
        "|/",
        f"*    {FIRST} [initial] a change",
    ]


def test_log_says_how_to_activate_when_nothing_is_active(tmp_path: Path) -> None:
    """The header explains the next step."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, body="Hi\n")])

    result = run_cli(project, "log", "--name", "bot")

    assert result.stdout.splitlines()[0] == "bot   active: none (run: prompt upgrade)"


def test_log_graph_is_plain_ascii_on_any_terminal(tmp_path: Path) -> None:
    """No box characters, so --ascii has nothing to change."""
    project = forked(tmp_path)
    env = replace(make_environment(project), stdout_encoding="ascii")

    result = CliRunner().invoke(main, ["log", "--name", "bot"], obj=env)

    assert result.stdout.isascii()
    assert result.stdout == run_cli(project, "log", "--name", "bot", "--ascii").stdout


def test_log_tree_draws_the_tree_from_the_root(tmp_path: Path) -> None:
    """--tree keeps the box characters, status column and markers at the end."""
    project = forked(tmp_path)
    (project / "prompts" / "bot" / "TAGS").write_text(f"prod {SECOND}\n")

    result = run_cli(project, "log", "--name", "bot", "--tree")

    lines = result.stdout.splitlines()
    assert "\u251c\u2500\u2500 " + SECOND in lines[3]
    assert lines[3].endswith(
        "sealed 2025-12-04 16:30 UTC  (head) (tag: prod) \u25c0 active"
    )
    assert lines[4].startswith("\u2514\u2500\u2500 20251203T090000Z")


def test_log_tree_ascii_replaces_the_box_characters(tmp_path: Path) -> None:
    """--tree --ascii draws with plus signs and bars."""
    result = run_cli(forked(tmp_path), "log", "--name", "bot", "--tree", "--ascii")

    assert "+-- " in result.stdout
    assert "\u251c" not in result.stdout
    assert "<- active" in result.stdout


def test_log_tree_falls_back_to_ascii_when_stdout_is_not_utf8(tmp_path: Path) -> None:
    """The encoding of stdout decides, without any flag."""
    project = forked(tmp_path)
    env = replace(make_environment(project), stdout_encoding="ascii")

    result = CliRunner().invoke(main, ["log", "--name", "bot", "--tree"], obj=env)

    assert "+-- " in result.stdout
    assert "\u2514" not in result.stdout


def test_log_long_adds_the_state_the_creation_time_and_the_file_path(
    tmp_path: Path,
) -> None:
    """Paths are relative to the project root."""
    result = run_cli(forked(tmp_path), "log", "--name", "bot", "--long")

    assert (
        f"sealed 2025-12-04 16:30 UTC  created 2025-12-01 10:15 UTC  "
        f"prompts/bot/{SECOND}.md"
    ) in result.stdout


def test_log_json_has_every_version_and_nothing_else_on_stdout(tmp_path: Path) -> None:
    """The shape from the spec."""
    result = run_cli(forked(tmp_path), "log", "--name", "bot", "--json")
    document = json.loads(result.stdout)

    assert (document["name"], document["active"]) == ("bot", SECOND)
    assert [item["id"] for item in document["versions"]] == [
        FIRST,
        SECOND,
        "20251203T090000Z",
    ]
    assert document["versions"][0]["children"] == [SECOND, "20251203T090000Z"]


def test_log_local_shows_the_times_in_the_local_zone(tmp_path: Path) -> None:
    """--local uses the environment's zone."""
    project = forked(tmp_path)
    env = replace(make_environment(project), zone=timezone(timedelta(hours=2)))

    result = CliRunner().invoke(
        main, ["log", "--name", "bot", "--long", "--local"], obj=env
    )

    assert "sealed 2025-12-04 18:30 +02:00  created 2025-12-01 12:15 +02:00" in (
        result.stdout
    )


def diffable(tmp_path: Path) -> Path:
    """Create a prompt whose active version differs from its parent."""
    versions = [
        make_version(
            FIRST, None, body="One\ntwo\n", config={"temperature": 0.2}, sealed=True
        ),
        make_version(
            SECOND,
            FIRST,
            body="One\n2\n",
            config={"temperature": 0.4, "seed": 1},
            sealed=True,
        ),
    ]
    return setup_bot(tmp_path, versions, active=SECOND)


def test_diff_defaults_to_the_active_version_against_its_parent(tmp_path: Path) -> None:
    """Headers, the body diff and the config block."""
    result = run_cli(diffable(tmp_path), "diff", "--name", "bot")

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == "\n".join(
        [
            f"from: {FIRST} [initial] a change",
            f"to: {SECOND} [fix] a change",
            "",
            f"--- a/{FIRST}",
            f"+++ b/{SECOND}",
            "@@ -1,2 +1,2 @@",
            " One",
            "-two",
            "+2",
            "",
            "+ seed: 1",
            "~ temperature: 0.2 -> 0.4",
            "",
        ]
    )


def test_diff_takes_from_and_to_as_ids_prefixes_or_tags(tmp_path: Path) -> None:
    """Plain targets work on both sides, so the direction can be reversed."""
    project = diffable(tmp_path)

    result = run_cli(
        project, "diff", "--name", "bot", "--from", "20251201", "--to", FIRST
    )

    assert result.stdout.startswith(f"from: {SECOND}")
    assert "-2\n+two\n" in result.stdout


def test_diff_says_no_differences_for_equal_versions(tmp_path: Path) -> None:
    """The headers stay and the statement follows."""
    project = diffable(tmp_path)

    result = run_cli(project, "diff", "--name", "bot", "--from", FIRST, "--to", FIRST)

    assert result.stdout.endswith("\nNo differences.\n")


def test_diff_exit_code_is_1_for_differences_and_0_for_none(tmp_path: Path) -> None:
    """Like git diff --exit-code, and without the flag the status is always 0."""
    project = diffable(tmp_path)

    different = run_cli(project, "diff", "--name", "bot", "--exit-code")
    same = run_cli(
        project, "diff", "--name", "bot", "--from", FIRST, "--to", FIRST, "--exit-code"
    )
    plain = run_cli(project, "diff", "--name", "bot")

    assert (different.exit_code, same.exit_code, plain.exit_code) == (1, 0, 0)


def test_diff_of_the_root_asks_for_from(tmp_path: Path) -> None:
    """E_NO_PARENT, with the flag to pass."""
    project = setup_bot(
        tmp_path, [make_version(FIRST, None, sealed=True)], active=FIRST
    )

    result = run_cli(project, "diff", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_NO_PARENT]" in result.stderr
    assert "hint: pass --from VERSION" in result.stderr


def test_diff_with_nothing_active_asks_for_to(tmp_path: Path) -> None:
    """E_NO_ACTIVE, with the flag to pass."""
    project = setup_bot(tmp_path, [make_version(FIRST, None, sealed=True)])

    result = run_cli(project, "diff", "--name", "bot")

    assert result.exit_code == 1
    assert "error[E_NO_ACTIVE]" in result.stderr
    assert "hint: pass --to VERSION" in result.stderr


def test_diff_uses_color_only_on_a_terminal_and_not_with_no_color(
    tmp_path: Path,
) -> None:
    """Escape codes appear on a terminal, and --no-color or NO_COLOR removes them."""
    project = diffable(tmp_path)
    terminal = make_environment(project, color_terminal=True)
    piped = make_environment(project)
    with_variable = make_environment(project, {"NO_COLOR": "1"}, color_terminal=True)

    runner = CliRunner()
    colored = runner.invoke(main, ["diff", "--name", "bot"], obj=terminal, color=True)
    uncolored = runner.invoke(
        main, ["diff", "--name", "bot", "--no-color"], obj=terminal, color=True
    )
    from_pipe = runner.invoke(main, ["diff", "--name", "bot"], obj=piped, color=True)
    from_variable = runner.invoke(
        main, ["diff", "--name", "bot"], obj=with_variable, color=True
    )

    assert "\x1b[32m+2\x1b[0m" in colored.stdout
    assert all("\x1b" not in r.stdout for r in (uncolored, from_pipe, from_variable))
