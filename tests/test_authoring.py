"""Tests for the plans built by the authoring commands."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from promptverse.apply import apply_plan
from promptverse.authoring import (
    DEFAULT_MESSAGE,
    NewPrompt,
    default_title,
    plan_add,
    plan_init,
    require_new_prompt,
    validate_message,
)
from promptverse.config import render_config
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.model import version_from_document
from promptverse.plan import MakeDir, Plan, RenameDir, WriteFile
from promptverse.promptdoc import PromptInfo, PromptInput
from promptverse.store import read_prompt
from promptverse.template import TEMPLATE_BODY
from promptverse.validate import validate_prompt

ROOT = Path("/project")


def init_plan(directory: str = "prompts", **facts: bool) -> Plan:
    """Plan an init with all the existence facts false unless given."""
    options = {"config_exists": False, "dir_exists": False, "force": False, **facts}
    return plan_init(ROOT, directory, **options)


def test_plan_init_writes_the_config_and_makes_the_directory() -> None:
    """A fresh project gets both, with the config first."""
    assert init_plan("src/prompts").operations == (
        WriteFile(ROOT / "prompts.toml", render_config("src/prompts"), is_new=True),
        MakeDir(ROOT / "src" / "prompts"),
    )


def test_plan_init_leaves_an_existing_directory_alone() -> None:
    """No MakeDir when the folder is already there."""
    assert init_plan(dir_exists=True).operations == (
        WriteFile(ROOT / "prompts.toml", render_config("prompts"), is_new=True),
    )


def test_plan_init_overwrites_an_existing_config_only_with_force() -> None:
    """With force the write is a change, not a creation."""
    operations = init_plan(config_exists=True, force=True).operations

    assert operations[0] == WriteFile(
        ROOT / "prompts.toml", render_config("prompts"), is_new=False
    )


def test_plan_init_refuses_to_overwrite_a_config_without_force() -> None:
    """E_CONFIG_EXISTS with a hint about --force."""
    with pytest.raises(PromptverseError) as caught:
        init_plan(config_exists=True)

    assert caught.value.code is ErrorCode.CONFIG_EXISTS
    assert caught.value.message == "prompts.toml already exists in /project"
    assert caught.value.hints == ("use --force to overwrite it",)


@pytest.mark.parametrize(
    ("typed", "written"),
    [
        ("./prompts/", "prompts"),
        ("a//b", "a/b"),
        ("a/../b", "b"),
        ("src/./prompts", "src/prompts"),
    ],
)
def test_plan_init_writes_the_directory_in_a_normal_form(
    typed: str, written: str
) -> None:
    """Dots and doubled slashes are folded away before the config is written."""
    first = init_plan(typed).operations[0]

    assert isinstance(first, WriteFile)
    assert first.content == render_config(written)


@pytest.mark.parametrize(
    "directory", ["..", "../x", "a/../../x", "/etc", "/project/prompts"]
)
def test_plan_init_rejects_a_directory_outside_the_project(directory: str) -> None:
    """Climbing out of the project, or an absolute path, is refused."""
    with pytest.raises(PromptverseError) as caught:
        init_plan(directory)

    assert caught.value.code is ErrorCode.DIR_OUTSIDE_PROJECT
    assert caught.value.message == f"init: dir '{directory}' is outside the project"


@pytest.mark.parametrize("directory", [".", "./", "a/..", ""])
def test_plan_init_rejects_the_project_root_as_the_prompts_directory(
    directory: str,
) -> None:
    """Prompts must not share a folder with the project's own files."""
    with pytest.raises(PromptverseError) as caught:
        init_plan(directory)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message.endswith("not the root")


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("added an example", "added an example"),
        ("  padded  ", "padded"),
        ("x" * 200, "x" * 200),
    ],
)
def test_validate_message_accepts_one_line_up_to_200_characters(
    typed: str, kept: str
) -> None:
    """Surrounding spaces are dropped, and 200 characters is allowed."""
    assert validate_message(typed) == kept


@pytest.mark.parametrize("typed", ["", "   ", "two\nlines", "carriage\rreturn", "\n"])
def test_validate_message_rejects_empty_and_multi_line_messages(typed: str) -> None:
    """An empty message or one with a line break is E_BAD_MESSAGE."""
    with pytest.raises(PromptverseError) as caught:
        validate_message(typed)

    assert caught.value.code is ErrorCode.BAD_MESSAGE
    assert caught.value.message == "the message must be one non-empty line"


def test_validate_message_rejects_a_message_over_200_characters() -> None:
    """The error says how long it was."""
    with pytest.raises(PromptverseError) as caught:
        validate_message("x" * 201)

    assert caught.value.code is ErrorCode.BAD_MESSAGE
    assert caught.value.message == "the message is 201 characters, the limit is 200"


NOW = datetime(2025, 12, 1, 10, 0, 0, tzinfo=UTC)
NEW_ID = "20251201T100000Z"
PROMPTS = Path("/project/prompts")
STAGING = PROMPTS / ".promptverse-tmp-t1"
INFO = PromptInfo("user onboarding", None, (), (), ())


def add(
    name: str = "onboarding",
    message: str = DEFAULT_MESSAGE,
    body: str = "Hello\n",
    *,
    exists: bool = False,
    prompts_dir: Path = PROMPTS,
    activate: bool = False,
    info: PromptInfo = INFO,
) -> NewPrompt:
    """Plan an add at a fixed time with a fixed staging token."""
    return plan_add(
        prompts_dir,
        name,
        info,
        message,
        body,
        NOW,
        "t1",
        exists=exists,
        activate=activate,
    )


def test_plan_add_builds_the_prompt_in_a_staging_directory_then_renames_it() -> None:
    """Three files are written into staging, and the rename comes last."""
    new = add()

    assert [type(op) for op in new.plan.operations] == [
        WriteFile,
        WriteFile,
        WriteFile,
        RenameDir,
    ]
    paths = [op.path for op in new.plan.operations if isinstance(op, WriteFile)]
    assert paths == [
        STAGING / "PROMPT.md",
        STAGING / f"{NEW_ID}.md",
        STAGING / "VERSION",
    ]
    assert new.plan.operations[-1] == RenameDir(STAGING, PROMPTS / "onboarding")
    assert new.version_id == NEW_ID


def test_plan_add_writes_a_draft_root_version_that_reads_back() -> None:
    """The version file has type initial, parent ROOT and no seal."""
    version_file = add(message="First draft").plan.operations[1]
    assert isinstance(version_file, WriteFile)

    version = version_from_document(
        NEW_ID, parse_document(version_file.content, "v.md"), "v.md"
    )

    assert (version.type, version.parent, version.message) == (
        "initial",
        None,
        "First draft",
    )
    assert (version.body, version.is_sealed) == ("Hello\n", False)


def test_plan_add_lists_the_root_in_the_changelog_and_leaves_version_empty() -> None:
    """PROMPT.md already has the root's line, and VERSION has no active ID."""
    prompt_md, _, active = add().plan.operations[:3]
    assert isinstance(prompt_md, WriteFile)
    assert isinstance(active, WriteFile)

    assert (
        f"ROOT -> {NEW_ID} (2025-12-01 10:00 UTC) [initial]: Initial version"
        in prompt_md.content
    )
    assert active.content == ""


def test_plan_add_normalizes_newlines_in_the_body() -> None:
    """CRLF input is stored with LF."""
    version_file = add(body="a\r\nb\r\n").plan.operations[1]

    assert isinstance(version_file, WriteFile)
    assert version_file.content.endswith("\n\na\nb\n")


def test_plan_add_refuses_a_prompt_that_already_exists() -> None:
    """E_PROMPT_EXISTS points at update."""
    with pytest.raises(PromptverseError) as caught:
        add(exists=True)

    assert caught.value.code is ErrorCode.PROMPT_EXISTS
    assert caught.value.message == "a prompt named 'onboarding' already exists"
    assert caught.value.hints == ("use 'prompt update' to add a version to it",)


@pytest.mark.parametrize(
    ("name", "message", "code"),
    [
        ("../x", DEFAULT_MESSAGE, ErrorCode.BAD_NAME),
        ("Upper", DEFAULT_MESSAGE, ErrorCode.BAD_NAME),
        ("onboarding", "", ErrorCode.BAD_MESSAGE),
        ("onboarding", "two\nlines", ErrorCode.BAD_MESSAGE),
    ],
)
def test_plan_add_rejects_a_bad_name_or_message(
    name: str, message: str, code: ErrorCode
) -> None:
    """The name and message are checked before anything is planned."""
    with pytest.raises(PromptverseError) as caught:
        add(name, message)

    assert caught.value.code is code


def test_the_template_body_is_a_single_todo_line_with_a_placeholder_example() -> None:
    """New prompts hold this until the author edits them."""
    dollar = chr(36)

    expected = (
        f"TODO: write your prompt here. Use {dollar}{{variable_name}} for inputs.\n"
    )

    assert expected == TEMPLATE_BODY


def test_a_planned_prompt_applies_to_disk_and_validates_with_only_no_active(
    tmp_path: Path,
) -> None:
    """Add builds a prompt that loads and validates, apart from W_NO_ACTIVE."""
    new = add(prompts_dir=tmp_path)

    apply_plan(new.plan, tmp_path)
    state = read_prompt(tmp_path, "onboarding")

    assert sorted(path.name for path in tmp_path.iterdir()) == ["onboarding"]
    assert [problem.code.value for problem in validate_prompt(state)] == ["W_NO_ACTIVE"]


def test_plan_add_previews_the_files_at_their_final_paths() -> None:
    """A dry run shows the real locations and never the staging name."""
    preview = add().preview

    assert [op.path for op in preview.operations if isinstance(op, WriteFile)] == [
        PROMPTS / "onboarding" / "PROMPT.md",
        PROMPTS / "onboarding" / f"{NEW_ID}.md",
        PROMPTS / "onboarding" / "VERSION",
    ]
    assert preview.notes == ("VERSION stays empty until the first upgrade",)
    assert not any(isinstance(op, RenameDir) for op in preview.operations)


def test_the_preview_and_the_plan_write_the_same_content() -> None:
    """Only the paths differ between what is shown and what is built."""
    new = add()
    built = [op.content for op in new.plan.operations if isinstance(op, WriteFile)]
    shown = [op.content for op in new.preview.operations if isinstance(op, WriteFile)]

    assert built == shown


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("user_onboarding", "user onboarding"),
        ("support-bot", "support bot"),
        ("a_b-c", "a b c"),
        ("x", "x"),
    ],
)
def test_default_title_turns_underscores_and_hyphens_into_spaces(
    name: str, title: str
) -> None:
    """The title is the name made readable."""
    assert default_title(name) == title


def test_require_new_prompt_accepts_a_free_valid_name() -> None:
    """Nothing is raised for a new prompt."""
    require_new_prompt("onboarding", exists=False)


def test_require_new_prompt_rejects_a_taken_name_with_a_hint_about_update() -> None:
    """E_PROMPT_EXISTS."""
    with pytest.raises(PromptverseError) as caught:
        require_new_prompt("onboarding", exists=True)

    assert caught.value.code is ErrorCode.PROMPT_EXISTS
    assert caught.value.hints == ("use 'prompt update' to add a version to it",)


def test_require_new_prompt_checks_the_name_before_the_existence() -> None:
    """A bad name is reported as a bad name even if something exists."""
    with pytest.raises(PromptverseError) as caught:
        require_new_prompt("../x", exists=True)

    assert caught.value.code is ErrorCode.BAD_NAME


def written(new: NewPrompt) -> dict[str, str]:
    """Map the file name of each file in a new prompt's plan to its content."""
    return {
        op.path.name: op.content
        for op in new.plan.operations
        if isinstance(op, WriteFile)
    }


def test_plan_add_with_activate_seals_the_root_and_points_version_at_it() -> None:
    """The version file carries a seal and VERSION holds its ID."""
    new = add(activate=True)
    files = written(new)

    assert (new.activated, new.version_id) == (True, NEW_ID)
    assert files["VERSION"] == f"{NEW_ID}\n"
    assert "sha256: " in files[f"{NEW_ID}.md"]
    assert "sealed_at: 20251201T100000Z\n" in files[f"{NEW_ID}.md"]


def test_plan_add_without_activate_leaves_the_root_a_draft() -> None:
    """The default is unchanged."""
    new = add()

    assert new.activated is False
    assert written(new)["VERSION"] == ""
    assert "sha256" not in written(new)[f"{NEW_ID}.md"]


def test_plan_add_with_activate_refuses_the_template_body() -> None:
    """E_UNEDITED_TEMPLATE, so --activate needs real text."""
    with pytest.raises(PromptverseError) as caught:
        add(body=TEMPLATE_BODY, activate=True)

    assert caught.value.code is ErrorCode.UNEDITED_TEMPLATE


def test_plan_add_with_activate_refuses_an_empty_body() -> None:
    """E_EMPTY_BODY."""
    with pytest.raises(PromptverseError) as caught:
        add(body="  \n", activate=True)

    assert caught.value.code is ErrorCode.EMPTY_BODY


def test_plan_add_with_activate_previews_the_active_note() -> None:
    """The dry run says the root becomes active."""
    assert add(activate=True).preview.notes == (
        "the root is sealed and VERSION points at it",
    )


def test_plan_add_with_activate_warns_about_undeclared_placeholders() -> None:
    """Only when inputs are declared, as with an upgrade."""
    info = PromptInfo(None, None, (PromptInput("a"),), (), ())
    body = f"{chr(36)}{{a}} {chr(36)}{{b}}\n"

    assert add(body=body, activate=True, info=info).warnings == (
        "warning[W_UNDECLARED_INPUT]: the body uses the placeholder 'b', "
        "which is not listed under inputs",
    )


def test_a_prompt_added_with_activate_applies_and_validates_clean(
    tmp_path: Path,
) -> None:
    """On disk it is sealed and active, and nothing is left to report."""
    apply_plan(add(prompts_dir=tmp_path, activate=True).plan, tmp_path)

    state = read_prompt(tmp_path, "onboarding")

    assert (state.active, state.versions[NEW_ID].is_sealed) == (NEW_ID, True)
    assert validate_prompt(state) == []
