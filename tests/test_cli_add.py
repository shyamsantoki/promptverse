"""Tests for the add command."""

from pathlib import Path

from builders import make_environment
from click.testing import CliRunner, Result

from promptverse.cli import main
from promptverse.config import render_config
from promptverse.store import read_prompt
from promptverse.template import TEMPLATE_BODY
from promptverse.validate import validate_prompt

NEW_ID = "20251201T100000Z"
PROMPTS = "prompts"


def make_project(tmp_path: Path) -> Path:
    """Create a project with a config and an empty prompts directory."""
    (tmp_path / "prompts.toml").write_text(render_config(PROMPTS))
    (tmp_path / PROMPTS).mkdir()
    return tmp_path


def run_add(
    cwd: Path,
    *args: str,
    interactive: bool = False,
    answers: str | None = None,
) -> Result:
    """Run ``prompt add`` in a folder with an injected environment."""
    env = make_environment(cwd, interactive=interactive)
    return CliRunner().invoke(main, ["add", *args], obj=env, input=answers)


def prompt_dir(project: Path, name: str = "onboarding") -> Path:
    """Return the directory of a prompt in the test project."""
    return project / PROMPTS / name


def test_add_creates_a_draft_root_with_the_template_body(tmp_path: Path) -> None:
    """With only a name, the prompt gets the defaults and the template text."""
    project = make_project(tmp_path)

    result = run_add(project, "--name", "onboarding")

    assert result.exit_code == 0
    assert result.stdout == (
        "Created prompt 'onboarding'\n"
        "  prompts/onboarding/PROMPT.md\n"
        f"  prompts/onboarding/{NEW_ID}.md\n"
        "  prompts/onboarding/VERSION\n"
        f"Edit prompts/onboarding/{NEW_ID}.md, "
        "then run: prompt upgrade --name onboarding\n"
    )
    version_file = prompt_dir(project) / f"{NEW_ID}.md"
    assert version_file.read_text().endswith(f"\n---\n\n{TEMPLATE_BODY}")
    assert (prompt_dir(project) / "VERSION").read_text() == ""


def test_add_writes_the_description_inputs_outputs_and_message_from_options(
    tmp_path: Path,
) -> None:
    """Every option ends up in PROMPT.md or the root version."""
    project = make_project(tmp_path)

    result = run_add(
        project,
        "--name", "user_onboarding",
        "--title", "Onboarding bot",
        "--description", "Asks the user questions.",
        "--input", "question: The next question",
        "--input", "tone",
        "--output", "A JSON object",
        "-m", "First draft",
        "--text", "Ask the user",
    )  # fmt: skip

    assert result.exit_code == 0
    directory = prompt_dir(project, "user_onboarding")
    assert (
        (directory / "PROMPT.md")
        .read_text()
        .startswith(
            "---\nname: Onboarding bot\npurpose: Asks the user questions.\n"
            "inputs:\n- name: question\n  description: The next question\n"
            "- name: tone\n"
            "outputs:\n- A JSON object\n---\n\n"
        )
    )
    version_text = (directory / f"{NEW_ID}.md").read_text()
    assert "message: First draft\n" in version_text
    assert version_text.endswith("---\n\nAsk the user\n")


def test_add_uses_the_name_as_a_readable_default_title(tmp_path: Path) -> None:
    """Underscores and hyphens become spaces."""
    project = make_project(tmp_path)

    run_add(project, "--name", "user_onboarding-bot")

    text = (prompt_dir(project, "user_onboarding-bot") / "PROMPT.md").read_text()
    assert text.startswith("---\nname: user onboarding bot\n---\n")


def test_add_reads_the_body_from_a_file(tmp_path: Path) -> None:
    """--from-file takes the file as it is."""
    project = make_project(tmp_path)
    (tmp_path / "body.txt").write_text("From a file\nsecond line\n")

    result = run_add(
        project, "--name", "onboarding", "--from-file", str(tmp_path / "body.txt")
    )

    assert result.exit_code == 0
    version_text = (prompt_dir(project) / f"{NEW_ID}.md").read_text()
    assert version_text.endswith("---\n\nFrom a file\nsecond line\n")


def test_add_refuses_standard_input_that_is_not_utf8(tmp_path: Path) -> None:
    """Invalid bytes are a usage error, as they are for a file."""
    project = make_project(tmp_path)

    result = CliRunner().invoke(
        main,
        ["add", "--name", "bad", "--from-file", "-"],
        obj=make_environment(project),
        input=b"\xff\xfe not utf-8",
    )

    assert result.exit_code == 2
    assert "standard input is not UTF-8" in result.stderr
    assert not (project / "prompts" / "bad").exists()


def test_add_drops_a_byte_order_mark_from_standard_input(tmp_path: Path) -> None:
    """The same rule as a file, which is read with utf-8-sig."""
    project = make_project(tmp_path)

    result = CliRunner().invoke(
        main,
        ["add", "--name", "bom", "--from-file", "-"],
        obj=make_environment(project),
        input=b"\xef\xbb\xbfhello\n",
    )

    assert result.exit_code == 0
    state = read_prompt(project / "prompts", "bom")
    assert [version.body for version in state.versions.values()] == ["hello\n"]


def test_add_reads_the_body_from_standard_input_with_a_dash(tmp_path: Path) -> None:
    """--from-file - reads stdin, and asks no questions even on a terminal."""
    project = make_project(tmp_path)

    result = run_add(
        project,
        "--name",
        "onboarding",
        "--from-file",
        "-",
        interactive=True,
        answers="piped body\n",
    )

    assert result.exit_code == 0
    assert "Title" not in result.stdout
    assert (
        (prompt_dir(project) / f"{NEW_ID}.md")
        .read_text()
        .endswith("---\n\npiped body\n")
    )


def test_add_refuses_both_from_file_and_text(tmp_path: Path) -> None:
    """The two ways of giving the body are exclusive, and this is a usage error."""
    project = make_project(tmp_path)

    result = run_add(project, "--name", "x", "--from-file", "a.txt", "--text", "b")

    assert result.exit_code == 2
    assert "use either --from-file or --text, not both" in result.stderr
    assert not prompt_dir(project, "x").exists()


def test_add_without_a_name_and_without_a_terminal_is_an_error(tmp_path: Path) -> None:
    """E_MISSING_OPTION names the flag, and nothing is created."""
    project = make_project(tmp_path)

    result = run_add(project)

    assert result.exit_code == 1
    assert result.stderr == (
        "error[E_MISSING_OPTION]: missing required option --name\n"
        "  hint: pass --name NAME\n"
    )
    assert list((project / PROMPTS).iterdir()) == []


def test_add_refuses_an_existing_prompt_before_asking_any_question(
    tmp_path: Path,
) -> None:
    """A taken name fails first, so nobody types answers for nothing."""
    project = make_project(tmp_path)
    prompt_dir(project).mkdir()

    result = run_add(project, "--name", "onboarding", interactive=True)

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr.startswith(
        "error[E_PROMPT_EXISTS]: a prompt named 'onboarding'"
    )


def test_add_rejects_a_bad_name_message_or_input_and_creates_nothing(
    tmp_path: Path,
) -> None:
    """Each bad value fails with its own error, and no staging folder is left."""
    project = make_project(tmp_path)

    bad_name = run_add(project, "--name", "../x")
    bad_message = run_add(project, "--name", "ok", "-m", "two\nlines")
    bad_input = run_add(project, "--name", "ok", "--input", "two words")

    assert "E_BAD_NAME" in bad_name.stderr
    assert "E_BAD_MESSAGE" in bad_message.stderr
    assert bad_input.exit_code == 2
    assert "is not a valid input name" in bad_input.stderr
    assert list((project / PROMPTS).iterdir()) == []


def test_add_without_a_project_suggests_init(tmp_path: Path) -> None:
    """E_NO_CONFIG with the init hint."""
    result = run_add(tmp_path, "--name", "x")

    assert result.exit_code == 1
    assert "error[E_NO_CONFIG]" in result.stderr
    assert "hint: run: prompt init" in result.stderr


def test_add_dry_run_shows_the_final_paths_and_writes_nothing(tmp_path: Path) -> None:
    """The preview never mentions the staging directory."""
    project = make_project(tmp_path)

    result = run_add(project, "--name", "onboarding", "--dry-run")

    assert result.exit_code == 0
    assert result.stdout == (
        "Planned changes:\n"
        "  create prompts/onboarding/PROMPT.md\n"
        f"  create prompts/onboarding/{NEW_ID}.md\n"
        "  create prompts/onboarding/VERSION\n"
        "  VERSION stays empty until the first upgrade\n"
    )
    assert list((project / PROMPTS).iterdir()) == []


def test_add_quiet_prints_nothing(tmp_path: Path) -> None:
    """-q hides the report but still creates the prompt."""
    project = make_project(tmp_path)

    result = run_add(project, "--name", "onboarding", "-q")

    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")
    assert prompt_dir(project).is_dir()


def test_add_asks_every_question_when_interactive(tmp_path: Path) -> None:
    """Name, title, description, inputs, outputs and message are all asked."""
    project = make_project(tmp_path)
    answers = "mybot\nMy Bot\nA helper bot\nq: The question\n\nA reply\n\nFirst draft\n"

    result = run_add(project, interactive=True, answers=answers)

    assert result.exit_code == 0
    for question in (
        "Prompt name",
        "Title [mybot]",
        "Description",
        "Input",
        "Output",
        "Message",
    ):
        assert question in result.stdout
    assert (
        (prompt_dir(project, "mybot") / "PROMPT.md")
        .read_text()
        .startswith(
            "---\nname: My Bot\npurpose: A helper bot\ninputs:\n- name: q\n"
            "  description: The question\noutputs:\n- A reply\n---\n"
        )
    )
    assert (
        "message: First draft\n"
        in (prompt_dir(project, "mybot") / f"{NEW_ID}.md").read_text()
    )


def test_add_accepts_every_default_when_the_answers_are_blank(tmp_path: Path) -> None:
    """Enter keeps the default title and message and leaves the rest empty."""
    project = make_project(tmp_path)

    result = run_add(
        project, "--name", "my-bot", interactive=True, answers="\n\n\n\n\n"
    )

    assert result.exit_code == 0
    assert (
        (prompt_dir(project, "my-bot") / "PROMPT.md")
        .read_text()
        .startswith("---\nname: my bot\n---\n")
    )
    assert (
        "message: Initial version\n"
        in (prompt_dir(project, "my-bot") / f"{NEW_ID}.md").read_text()
    )


def test_add_skips_the_questions_that_options_already_answer(tmp_path: Path) -> None:
    """Only what is missing is asked, here the description and the lists."""
    project = make_project(tmp_path)

    result = run_add(
        project,
        "--name", "x", "--title", "T", "--input", "a", "--output", "o", "-m", "M",
        interactive=True,
        answers="Only this\n",
    )  # fmt: skip

    assert result.exit_code == 0
    assert "Title" not in result.stdout
    assert "Message" not in result.stdout
    assert (
        "purpose: Only this\n" in (prompt_dir(project, "x") / "PROMPT.md").read_text()
    )


def test_a_prompt_made_by_add_validates_with_only_the_no_active_warning(
    tmp_path: Path,
) -> None:
    """What add writes is accepted by validate, apart from W_NO_ACTIVE."""
    project = make_project(tmp_path)
    run_add(project, "--name", "onboarding", "--input", "question")

    state = read_prompt(project / PROMPTS, "onboarding")

    assert [problem.code.value for problem in validate_prompt(state)] == ["W_NO_ACTIVE"]


def test_add_activate_seals_and_activates_the_root(tmp_path: Path) -> None:
    """The prompt is created sealed, VERSION points at it, and the hint is replaced."""
    project = make_project(tmp_path)

    result = run_add(
        project, "--name", "onboarding", "--text", "Ask the user", "--activate"
    )

    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout.endswith(f"upgrade: none -> {NEW_ID} (sealed)\n")
    assert "Edit " not in result.stdout
    assert (prompt_dir(project) / "VERSION").read_text() == f"{NEW_ID}\n"
    assert "sha256: " in (prompt_dir(project) / f"{NEW_ID}.md").read_text()


def test_add_activate_without_a_body_fails_before_any_question(tmp_path: Path) -> None:
    """The template can never be activated, so nothing is asked or created."""
    project = make_project(tmp_path)

    result = run_add(project, "--name", "onboarding", "--activate", interactive=True)

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == (
        "error[E_UNEDITED_TEMPLATE]: "
        "--activate needs the prompt text, not the template\n"
        "  hint: pass --from-file PATH or --text TEXT\n"
    )
    assert list((project / PROMPTS).iterdir()) == []


def test_add_activate_refuses_a_blank_body_and_creates_nothing(tmp_path: Path) -> None:
    """E_EMPTY_BODY, with no staging folder left behind."""
    project = make_project(tmp_path)

    result = run_add(project, "--name", "onboarding", "--text", "   ", "--activate")

    assert result.exit_code == 1
    assert "error[E_EMPTY_BODY]" in result.stderr
    assert list((project / PROMPTS).iterdir()) == []


def test_add_activate_works_with_a_file_and_validates_clean(tmp_path: Path) -> None:
    """Add then validate has nothing to report once the root is active."""
    project = make_project(tmp_path)
    (tmp_path / "body.txt").write_text("From a file\n")

    result = run_add(
        project,
        "--name",
        "onboarding",
        "--from-file",
        str(tmp_path / "body.txt"),
        "--activate",
    )
    state = read_prompt(project / PROMPTS, "onboarding")

    assert result.exit_code == 0
    assert validate_prompt(state) == []


def test_add_activate_warns_about_placeholders_missing_from_the_inputs(
    tmp_path: Path,
) -> None:
    """The warning goes to stderr, and the prompt is still created."""
    project = make_project(tmp_path)
    body = f"{chr(36)}{{a}} {chr(36)}{{b}}"

    result = run_add(
        project, "--name", "onboarding", "--input", "a", "--text", body, "--activate"
    )

    assert result.exit_code == 0
    assert result.stderr == (
        "warning[W_UNDECLARED_INPUT]: the body uses the placeholder 'b', "
        "which is not listed under inputs\n"
    )


def test_add_activate_dry_run_says_the_root_becomes_active(tmp_path: Path) -> None:
    """The preview shows the note and writes nothing."""
    project = make_project(tmp_path)

    result = run_add(
        project, "--name", "onboarding", "--text", "Ask", "--activate", "--dry-run"
    )

    assert result.exit_code == 0
    assert result.stdout.endswith("  the root is sealed and VERSION points at it\n")
    assert list((project / PROMPTS).iterdir()) == []
