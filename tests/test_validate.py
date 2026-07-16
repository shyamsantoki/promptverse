"""Tests for the validate checks."""

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from builders import FIRST, SECOND, THIRD, make_state, make_version

from promptverse.changelog import END_MARKER, START_MARKER, render_changelog
from promptverse.config import parse_config
from promptverse.errors import ErrorCode, PromptverseError, WarningCode
from promptverse.model import Version
from promptverse.store import LoadProblem, PromptState
from promptverse.validate import (
    Problem,
    Severity,
    check_active,
    check_files,
    check_id_order,
    check_prompt_md,
    check_seals,
    check_tags,
    check_tree,
    check_unedited_drafts,
    check_unknown_keys,
    format_problem,
    has_failures,
    problem_to_json,
    report_to_json,
    validate_config,
    validate_project,
    validate_prompt,
)

ERROR = Problem(
    "onboarding", ErrorCode.ROOT_COUNT, Severity.ERROR, "onboarding", "no root version"
)
WARNING = Problem(
    "onboarding",
    WarningCode.NO_ACTIVE,
    Severity.WARNING,
    "onboarding/VERSION",
    "nothing is active",
)


def test_format_problem_writes_severity_code_path_and_message() -> None:
    """The line starts like the error output of the other commands."""
    assert format_problem(ERROR) == "error[E_ROOT_COUNT] onboarding: no root version"


def test_format_problem_marks_a_warning_as_a_warning() -> None:
    """Warnings use the same layout with their own word."""
    assert format_problem(WARNING) == (
        "warning[W_NO_ACTIVE] onboarding/VERSION: nothing is active"
    )


@pytest.mark.parametrize(
    ("problems", "strict", "expected"),
    [
        ([], False, False),
        ([], True, False),
        ([WARNING], False, False),
        ([WARNING], True, True),
        ([ERROR], False, True),
        ([ERROR], True, True),
        ([WARNING, ERROR], False, True),
    ],
)
def test_has_failures_counts_warnings_only_in_strict_mode(
    problems: list[Problem], strict: bool, expected: bool
) -> None:
    """Errors always fail, warnings fail only with --strict."""
    assert has_failures(problems, strict) is expected


def test_problem_to_json_uses_plain_strings() -> None:
    """Codes and severities are written as their text, ready for json.dumps."""
    assert problem_to_json(WARNING) == {
        "prompt": "onboarding",
        "code": "W_NO_ACTIVE",
        "severity": "warning",
        "path": "onboarding/VERSION",
        "message": "nothing is active",
    }


def test_problem_to_json_keeps_a_missing_prompt_as_null() -> None:
    """A problem in the config file belongs to no prompt."""
    problem = Problem(
        None, WarningCode.UNKNOWN_KEY, Severity.WARNING, "prompts.toml", "x"
    )

    assert problem_to_json(problem)["prompt"] is None


def test_report_to_json_is_ok_when_there_are_only_warnings() -> None:
    """Warnings are listed but do not make the report fail."""
    report = report_to_json([WARNING], strict=False)

    assert report["ok"] is True
    assert report["problems"] == [problem_to_json(WARNING)]


def test_report_to_json_is_not_ok_for_a_warning_in_strict_mode() -> None:
    """--strict turns the same warning into a failure."""
    assert report_to_json([WARNING], strict=True)["ok"] is False


def test_report_to_json_is_ok_and_empty_for_a_clean_project() -> None:
    """No problems is a pass."""
    assert report_to_json([], strict=False) == {"ok": True, "problems": []}


def codes(problems: list[Problem]) -> list[str]:
    """List the codes of some problems, as text."""
    return [problem.code.value for problem in problems]


def test_check_files_is_empty_for_a_clean_directory() -> None:
    """Nothing wrong with the files means nothing to report."""
    assert check_files(make_state()) == []


def test_check_files_reports_a_load_error_with_its_file_as_the_path() -> None:
    """The error keeps its code, and the file name moves from message to path."""
    error = PromptverseError(
        ErrorCode.FIELD, "20251130T190234Z.md: missing required field: type"
    )
    state = make_state(errors=[LoadProblem("20251130T190234Z.md", error)])

    assert check_files(state) == [
        Problem(
            "onboarding",
            ErrorCode.FIELD,
            Severity.ERROR,
            "onboarding/20251130T190234Z.md",
            "missing required field: type",
        )
    ]


def test_check_files_keeps_the_line_number_of_a_tags_error() -> None:
    """A TAGS message starts with the line, so it is kept whole."""
    error = PromptverseError(ErrorCode.TAGS_FORMAT, "TAGS:2: tag 'prod' appears twice")
    problem = check_files(make_state(errors=[LoadProblem("TAGS", error)]))[0]

    assert (problem.path, problem.message) == (
        "onboarding/TAGS",
        "TAGS:2: tag 'prod' appears twice",
    )


def test_check_files_reports_names_that_look_like_ids_stale_files_and_stray_files() -> (
    None
):
    """Each kind gets its own code and severity, in a fixed order."""
    state = make_state(
        bad_version_files=["20251139T190234Z.md"],
        stale_files=[".promptverse-bak-0001"],
        stray_files=["notes.txt"],
    )

    problems = check_files(state)

    assert codes(problems) == ["E_BAD_VERSION_ID", "W_STALE_TEMP", "W_STRAY_FILE"]
    assert [problem.severity for problem in problems] == [
        Severity.ERROR,
        Severity.WARNING,
        Severity.WARNING,
    ]
    assert [problem.path for problem in problems] == [
        "onboarding/20251139T190234Z.md",
        "onboarding/.promptverse-bak-0001",
        "onboarding/notes.txt",
    ]


def test_check_tree_is_empty_for_a_proper_tree() -> None:
    """One root, real parents and no cycle is fine, even with a fork."""
    state = make_state(
        make_version(FIRST, None),
        make_version(SECOND, FIRST),
        make_version(THIRD, FIRST),
    )

    assert check_tree(state) == []


def test_check_tree_reports_a_prompt_with_no_versions() -> None:
    """An empty directory has no root."""
    problems = check_tree(make_state())

    assert [(p.code, p.path) for p in problems] == [
        (ErrorCode.ROOT_COUNT, "onboarding")
    ]
    assert problems[0].message == "no root version, expected exactly one"


def test_check_tree_lists_every_root_when_there_are_several() -> None:
    """Two roots are an error that names both."""
    problems = check_tree(
        make_state(make_version(SECOND, None), make_version(FIRST, None))
    )

    assert problems[0].message == f"2 roots: {FIRST}, {SECOND}, expected exactly one"


def test_check_tree_reports_a_parent_that_does_not_exist() -> None:
    """A version whose parent is missing is flagged on its own file."""
    state = make_state(make_version(FIRST, None), make_version(THIRD, SECOND))

    assert check_tree(state) == [
        Problem(
            "onboarding",
            ErrorCode.PARENT_MISSING,
            Severity.ERROR,
            f"onboarding/{THIRD}.md",
            f"parent {SECOND} does not exist",
        )
    ]


def test_check_tree_reports_a_cycle_and_the_versions_in_it() -> None:
    """Two versions that name each other as parent form a cycle, and no root remains."""
    state = make_state(make_version(FIRST, SECOND), make_version(SECOND, FIRST))

    problems = check_tree(state)

    assert codes(problems) == ["E_ROOT_COUNT", "E_CYCLE"]
    assert problems[1].message == f"parent links form a cycle: {FIRST}, {SECOND}"


def test_check_active_is_empty_for_a_sealed_active_version() -> None:
    """A pointer to a sealed version is correct."""
    state = make_state(make_version(FIRST, None, sealed=True), active=FIRST)

    assert check_active(state) == []


def test_check_active_warns_when_nothing_is_active() -> None:
    """A new prompt has no active version until the first upgrade."""
    problems = check_active(make_state(make_version(FIRST, None)))

    assert [(p.code, p.severity, p.path) for p in problems] == [
        (WarningCode.NO_ACTIVE, Severity.WARNING, "onboarding/VERSION")
    ]


def test_check_active_reports_a_pointer_to_a_missing_version() -> None:
    """VERSION must name a version that exists."""
    problems = check_active(
        make_state(make_version(FIRST, None, sealed=True), active=SECOND)
    )

    assert codes(problems) == ["E_ACTIVE_MISSING"]
    assert problems[0].message == f"it names {SECOND}, which does not exist"


def test_check_active_does_not_repeat_an_error_for_a_version_that_failed_to_load() -> (
    None
):
    """The file exists, so its own load error is the only one to show."""
    error = PromptverseError(ErrorCode.FIELD, f"{SECOND}.md: missing field: message")
    state = make_state(
        make_version(FIRST, None, sealed=True),
        active=SECOND,
        errors=[LoadProblem(f"{SECOND}.md", error)],
    )

    assert check_active(state) == []


def test_check_active_names_merge_conflict_markers_in_version() -> None:
    """After a conflicted merge the message says what to do about the file."""
    conflict = f"<<<<<<< ours\n{FIRST}\n=======\n{SECOND}\n>>>>>>> theirs"
    state = make_state(make_version(FIRST, None, sealed=True), active=conflict)

    problems = check_active(state)

    assert codes(problems) == ["E_FIELD"]
    assert problems[0].path == "onboarding/VERSION"
    assert problems[0].message == (
        "it holds merge conflict markers, keep one version ID and remove the rest"
    )


def test_check_active_reports_a_pointer_to_a_draft() -> None:
    """A draft can never be active."""
    problems = check_active(make_state(make_version(FIRST, None), active=FIRST))

    assert codes(problems) == ["E_ACTIVE_UNSEALED"]
    assert problems[0].message == f"the active version {FIRST} is a draft"


def test_check_seals_accepts_untouched_sealed_versions_and_ignores_drafts() -> None:
    """Only a hash that no longer matches is a problem."""
    state = make_state(
        make_version(FIRST, None, sealed=True, config={"model": "gpt-4o"}),
        make_version(SECOND, FIRST),
    )

    assert check_seals(state) == []


def test_check_seals_reports_a_body_edited_after_sealing() -> None:
    """Changing a sealed body makes the stored hash stale."""
    sealed = make_version(FIRST, None, sealed=True)
    state = make_state(replace(sealed, body="edited\n"))

    problems = check_seals(state)

    assert [(p.code, p.path) for p in problems] == [
        (ErrorCode.SEAL_MISMATCH, f"onboarding/{FIRST}.md")
    ]
    assert problems[0].message.startswith(
        "body or config changed after sealing (stored "
    )


def test_check_seals_reports_a_config_edited_after_sealing() -> None:
    """The hash covers config as well as the body."""
    sealed = make_version(FIRST, None, sealed=True, config={"temperature": 0.2})

    assert codes(
        check_seals(make_state(replace(sealed, config={"temperature": 0.9})))
    ) == ["E_SEAL_MISMATCH"]


def test_check_seals_does_not_mind_a_changed_message_or_parent() -> None:
    """Those fields are outside the hash, so delete can rewrite parent safely."""
    sealed = make_version(SECOND, FIRST, sealed=True)

    assert (
        check_seals(make_state(replace(sealed, message="reworded", parent=None))) == []
    )


def test_check_tags_is_empty_when_tags_point_at_sealed_versions() -> None:
    """A good tag is not a problem."""
    state = make_state(make_version(FIRST, None, sealed=True), tags={"prod": FIRST})

    assert check_tags(state) == []


def test_check_tags_reports_a_tag_for_a_missing_version() -> None:
    """A tag that names nothing is an error."""
    problems = check_tags(make_state(make_version(FIRST, None), tags={"prod": SECOND}))

    assert [(p.code, p.severity, p.path) for p in problems] == [
        (ErrorCode.TAG_MISSING, Severity.ERROR, "onboarding/TAGS")
    ]
    assert problems[0].message == f"tag 'prod' points at {SECOND}, which does not exist"


def test_check_tags_warns_about_a_tag_on_a_draft_and_sorts_by_tag() -> None:
    """A draft is allowed to be tagged, but validate says so."""
    state = make_state(make_version(FIRST, None), tags={"zeta": FIRST, "alpha": FIRST})

    problems = check_tags(state)

    assert codes(problems) == ["W_TAG_DRAFT", "W_TAG_DRAFT"]
    assert [p.message for p in problems] == [
        f"tag 'alpha' points at the draft {FIRST}",
        f"tag 'zeta' points at the draft {FIRST}",
    ]


def test_check_unedited_drafts_warns_about_a_copy_of_the_parent() -> None:
    """A draft that still equals its parent has not been edited."""
    state = make_state(
        make_version(FIRST, None, sealed=True), make_version(SECOND, FIRST)
    )

    problems = check_unedited_drafts(state)

    assert [(p.code, p.path) for p in problems] == [
        (WarningCode.UNEDITED_COPY, f"onboarding/{SECOND}.md")
    ]


@pytest.mark.parametrize(
    ("draft_body", "draft_config"),
    [("changed\n", None), ("text\n", {"model": "gpt-4o"})],
)
def test_check_unedited_drafts_accepts_a_draft_that_differs(
    draft_body: str, draft_config: Mapping[str, object] | None
) -> None:
    """A different body or config means the draft has been edited."""
    parent = make_version(FIRST, None, sealed=True)
    draft = make_version(SECOND, FIRST, body=draft_body, config=draft_config)

    assert check_unedited_drafts(make_state(parent, draft)) == []


def test_check_unedited_drafts_treats_missing_and_empty_config_as_equal() -> None:
    """A draft with config {} is still a copy of a parent with no config."""
    state = make_state(
        make_version(FIRST, None, sealed=True), make_version(SECOND, FIRST, config={})
    )

    assert codes(check_unedited_drafts(state)) == ["W_UNEDITED_COPY"]


def test_check_unedited_drafts_ignores_sealed_versions_and_the_root() -> None:
    """Only drafts with a parent are checked."""
    state = make_state(
        make_version(FIRST, None), make_version(SECOND, FIRST, sealed=True)
    )

    assert check_unedited_drafts(state) == []


def test_check_id_order_warns_when_a_child_is_not_later_than_its_parent() -> None:
    """Equal and earlier IDs are both out of order."""
    state = make_state(
        make_version(SECOND, None),
        make_version(FIRST, SECOND),
        make_version(THIRD, THIRD),
    )

    problems = check_id_order(state)

    assert [(p.code, p.path) for p in problems] == [
        (WarningCode.ID_ORDER, f"onboarding/{FIRST}.md"),
        (WarningCode.ID_ORDER, f"onboarding/{THIRD}.md"),
    ]
    assert problems[0].message == f"its ID is not later than its parent {SECOND}"


def test_check_id_order_is_empty_for_ordered_ids_and_ignores_missing_parents() -> None:
    """A normal chain is fine, and a missing parent is the tree check's business."""
    state = make_state(
        make_version(FIRST, None),
        make_version(SECOND, FIRST),
        make_version(THIRD, "20250101T000000Z"),
    )

    assert check_id_order(state) == []


def test_check_unknown_keys_reports_each_key_in_version_then_file_order() -> None:
    """Unknown keys are warnings, kept in the order they appear."""
    state = make_state(
        make_version(SECOND, FIRST, extra={"owner": "ana", "reviewed": True}),
        make_version(FIRST, None, extra={"ticket": "X-1"}),
    )

    problems = check_unknown_keys(state)

    assert [(p.code, p.path, p.message) for p in problems] == [
        (WarningCode.UNKNOWN_KEY, f"onboarding/{FIRST}.md", "unknown key 'ticket'"),
        (WarningCode.UNKNOWN_KEY, f"onboarding/{SECOND}.md", "unknown key 'owner'"),
        (WarningCode.UNKNOWN_KEY, f"onboarding/{SECOND}.md", "unknown key 'reviewed'"),
    ]


def test_check_unknown_keys_is_empty_for_versions_with_only_known_keys() -> None:
    """No extra keys, no warnings."""
    assert check_unknown_keys(make_state(make_version(FIRST, None))) == []


def prompt_md(front: str = "name: onboarding\n", region: str | None = "") -> str:
    """Build a PROMPT.md file. A region of None leaves the changelog markers out."""
    markers = "" if region is None else f"{START_MARKER}\n{region}{END_MARKER}\n"
    return f"---\n{front}---\n\n{markers}"


def test_check_prompt_md_is_empty_for_a_good_file() -> None:
    """A well-formed PROMPT.md has nothing to report."""
    assert check_prompt_md(make_state(prompt_md=prompt_md())) == []


def test_check_prompt_md_reports_a_missing_file_as_an_error() -> None:
    """Every prompt needs a PROMPT.md, so its absence is E_PROMPT_MD_MISSING."""
    problems = check_prompt_md(make_state())

    assert [(p.code, p.severity, p.path, p.message) for p in problems] == [
        (
            ErrorCode.PROMPT_MD_MISSING,
            Severity.ERROR,
            "onboarding/PROMPT.md",
            "the file is missing, every prompt needs a PROMPT.md",
        )
    ]


def test_check_prompt_md_reports_broken_front_matter_on_the_file() -> None:
    """A file without the opening delimiter is E_FRONTMATTER."""
    problems = check_prompt_md(make_state(prompt_md="name: x\n"))

    assert [(p.code, p.severity, p.path, p.message) for p in problems] == [
        (
            ErrorCode.FRONTMATTER,
            Severity.ERROR,
            "onboarding/PROMPT.md",
            "line 1 must be exactly '---'",
        )
    ]


def test_check_prompt_md_reports_a_field_of_the_wrong_type() -> None:
    """A number as the name is E_FIELD."""
    problems = check_prompt_md(make_state(prompt_md=prompt_md("name: 5\n")))

    assert [(p.code, p.message) for p in problems] == [
        (ErrorCode.FIELD, "field 'name' must be text, not int")
    ]


def test_check_prompt_md_warns_about_unknown_keys_in_file_order() -> None:
    """Unknown keys are kept and reported."""
    problems = check_prompt_md(
        make_state(prompt_md=prompt_md("zebra: 1\nowner: ana\n"))
    )

    assert [(p.code, p.path, p.message) for p in problems] == [
        (WarningCode.UNKNOWN_KEY, "onboarding/PROMPT.md", "unknown key 'zebra'"),
        (WarningCode.UNKNOWN_KEY, "onboarding/PROMPT.md", "unknown key 'owner'"),
    ]


def current_prompt_md(*versions: Version) -> str:
    """Build a PROMPT.md whose changelog region is exactly what sync would write."""
    return prompt_md(region=render_changelog(versions) + "\n")


def test_check_prompt_md_accepts_a_changelog_that_is_up_to_date() -> None:
    """A region equal to the generated one is not stale."""
    versions = (make_version(FIRST, None), make_version(SECOND, FIRST))
    state = make_state(*versions, prompt_md=current_prompt_md(*versions))

    assert check_prompt_md(state) == []


def test_check_prompt_md_accepts_an_up_to_date_changelog_with_crlf_newlines() -> None:
    """Line endings alone do not make the changelog stale."""
    version = make_version(FIRST, None)
    text = current_prompt_md(version).replace("\n", "\r\n")

    assert check_prompt_md(make_state(version, prompt_md=text)) == []


def test_check_prompt_md_warns_when_the_changelog_is_out_of_date() -> None:
    """A version added by hand makes the region stale."""
    state = make_state(
        make_version(FIRST, None), prompt_md=prompt_md(region="old line\n")
    )

    problems = check_prompt_md(state)

    assert [(p.code, p.severity, p.path) for p in problems] == [
        (WarningCode.CHANGELOG_STALE, Severity.WARNING, "onboarding/PROMPT.md")
    ]
    assert problems[0].message == "the changelog is out of date, run: prompt sync"


def test_check_prompt_md_skips_the_stale_check_while_a_version_cannot_load() -> None:
    """The expected changelog is unknown, so a stale warning would only be noise."""
    error = PromptverseError(ErrorCode.FIELD, f"{SECOND}.md: missing field: message")
    state = make_state(
        make_version(FIRST, None),
        prompt_md=prompt_md(region="old line\n"),
        errors=[LoadProblem(f"{SECOND}.md", error)],
    )

    assert check_prompt_md(state) == []


@pytest.mark.parametrize(
    "text",
    [
        prompt_md(region=None),
        prompt_md(region="") + START_MARKER + "\n",
        prompt_md(region="") + END_MARKER + "\n",
    ],
)
def test_check_prompt_md_warns_when_the_markers_are_missing_or_repeated(
    text: str,
) -> None:
    """The tool never guesses which markers to use, so it asks for them to be fixed."""
    problems = check_prompt_md(make_state(prompt_md=text))

    assert codes(problems) == ["W_CHANGELOG_MARKERS"]
    assert (
        problems[0].message
        == "the changelog markers are missing or not used exactly once"
    )


def test_check_prompt_md_skips_the_changelog_when_the_front_matter_is_broken() -> None:
    """Only the front matter error is reported, not a second warning."""
    assert codes(check_prompt_md(make_state(prompt_md="no front matter"))) == [
        "E_FRONTMATTER"
    ]


DOLLAR = chr(36)
TWO_VARIABLES = f"Ask {DOLLAR}{{question}} in a {DOLLAR}{{tone}} tone\n"
BOTH_INPUTS = "inputs:\n  - name: question\n  - name: tone\n"


def inputs_state(
    front: str, body: str = TWO_VARIABLES, active: bool = True
) -> PromptState:
    """Build a prompt with one sealed version and the given PROMPT.md front matter."""
    version = make_version(FIRST, None, body=body, sealed=True)
    text = prompt_md(front, region=render_changelog([version]) + "\n")
    return make_state(version, active=FIRST if active else None, prompt_md=text)


def test_check_prompt_md_accepts_inputs_that_match_the_active_body() -> None:
    """Every placeholder is declared and every input is used."""
    assert check_prompt_md(inputs_state(BOTH_INPUTS)) == []


def test_check_prompt_md_warns_about_a_placeholder_that_is_not_declared() -> None:
    """The body uses {tone} but PROMPT.md only lists the question."""
    problems = check_prompt_md(inputs_state("inputs:\n  - name: question\n"))

    assert [(p.code, p.path) for p in problems] == [
        (WarningCode.UNDECLARED_INPUT, "onboarding/PROMPT.md")
    ]
    assert problems[0].message == (
        f"the active version {FIRST} uses the placeholder 'tone', "
        "which is not listed under inputs"
    )


def test_check_prompt_md_warns_about_an_input_the_body_does_not_use() -> None:
    """A declared input that no placeholder uses is flagged."""
    problems = check_prompt_md(inputs_state(BOTH_INPUTS + "  - name: language\n"))

    assert [(p.code, p.message) for p in problems] == [
        (
            WarningCode.UNUSED_INPUT,
            f"input 'language' is not used by the active version {FIRST}",
        )
    ]


def test_check_prompt_md_lists_undeclared_before_unused_inputs() -> None:
    """Both directions can be reported at once, in a fixed order."""
    problems = check_prompt_md(inputs_state("inputs:\n  - name: other\n"))

    assert codes(problems) == [
        "W_UNDECLARED_INPUT",
        "W_UNDECLARED_INPUT",
        "W_UNUSED_INPUT",
    ]
    assert [p.message.split("'")[1] for p in problems] == ["question", "tone", "other"]


@pytest.mark.parametrize(
    "state",
    [
        inputs_state(BOTH_INPUTS, active=False),
        inputs_state("name: onboarding\n"),
        inputs_state("inputs: []\n"),
    ],
)
def test_check_prompt_md_skips_the_input_checks_without_an_active_version_or_inputs(
    state: PromptState,
) -> None:
    """Nothing active, or no inputs declared, leaves nothing to compare."""
    assert check_prompt_md(state) == []


def clean_state() -> PromptState:
    """Build a prompt with nothing wrong: two sealed versions, a tag and a fresh log."""
    versions = (
        make_version(FIRST, None, sealed=True),
        make_version(SECOND, FIRST, body="changed\n", sealed=True),
    )
    return make_state(
        *versions,
        active=SECOND,
        tags={"prod": SECOND},
        prompt_md=current_prompt_md(*versions),
    )


def test_validate_prompt_is_empty_for_a_clean_prompt() -> None:
    """A well-kept prompt passes every check."""
    assert validate_prompt(clean_state()) == []


def test_validate_prompt_runs_the_checks_in_a_fixed_order() -> None:
    """Problems come out grouped by check, so the output is stable."""
    sealed = make_version(FIRST, None, sealed=True)
    state = make_state(
        replace(sealed, body="edited\n", extra={"owner": "ana"}),
        make_version(SECOND, FIRST),
        tags={"prod": THIRD},
        stray_files=["notes.txt"],
    )

    assert codes(validate_prompt(state)) == [
        "W_STRAY_FILE",
        "W_NO_ACTIVE",
        "E_SEAL_MISMATCH",
        "E_TAG_MISSING",
        "W_UNKNOWN_KEY",
        "E_PROMPT_MD_MISSING",
    ]


CONFIG_PATH = Path("/project/prompts.toml")


def test_validate_config_warns_about_unknown_keys_in_the_config_file() -> None:
    """Unknown keys belong to no prompt and name the config file."""
    config = parse_config(
        {"format_version": 1, "dir": "p", "colour": "red"}, CONFIG_PATH
    )

    assert validate_config(config) == [
        Problem(
            None,
            WarningCode.UNKNOWN_KEY,
            Severity.WARNING,
            "prompts.toml",
            "unknown key 'colour'",
        )
    ]


def test_validate_project_lists_config_problems_before_each_prompt() -> None:
    """The config comes first, then prompts in the order given."""
    config = parse_config(
        {"format_version": 1, "dir": "p", "colour": "red"}, CONFIG_PATH
    )
    broken = make_state()

    assert codes(validate_project(config, [clean_state(), broken])) == [
        "W_UNKNOWN_KEY",
        "E_ROOT_COUNT",
        "W_NO_ACTIVE",
        "E_PROMPT_MD_MISSING",
    ]


def test_check_prompt_md_does_not_call_an_unreadable_file_missing() -> None:
    """The load error already says what is wrong, so there is no second report."""
    error = PromptverseError(ErrorCode.FRONTMATTER, "PROMPT.md: not valid UTF-8 text")
    state = make_state(errors=[LoadProblem("PROMPT.md", error)])

    assert check_prompt_md(state) == []
    assert codes(check_files(state)) == ["E_FRONTMATTER"]
