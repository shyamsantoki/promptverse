"""Tests for the add command."""

from pathlib import Path

from builders import make_environment
from click.testing import CliRunner, Result

from promptverse.authoring import TEMPLATE_BODY
from promptverse.cli import main
from promptverse.config import render_config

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
