"""Tests for the init command."""

from pathlib import Path

from builders import make_environment
from click.testing import CliRunner, Result

from promptverse.cli import main
from promptverse.config import load_config, render_config

SUGGESTION = (
    "Add these lines to .gitignore:\n  .promptverse-tmp-*\n  .promptverse-bak-*\n"
)


def run_init(
    cwd: Path,
    *args: str,
    interactive: bool = False,
    answers: str | None = None,
    environ: dict[str, str] | None = None,
) -> Result:
    """Run ``prompt init`` in a folder with an injected environment."""
    env = make_environment(cwd, environ, interactive=interactive)
    return CliRunner().invoke(main, ["init", *args], obj=env, input=answers)


def test_init_creates_the_config_and_the_default_directory(tmp_path: Path) -> None:
    """With no options, the directory is called prompts."""
    result = run_init(tmp_path)

    assert result.exit_code == 0
    assert (
        result.stdout
        == f"Created prompts.toml\nCreated directory prompts\n{SUGGESTION}"
    )
    assert (tmp_path / "prompts.toml").read_text() == render_config("prompts")
    assert (tmp_path / "prompts").is_dir()


def test_init_creates_a_nested_directory_given_with_dir(tmp_path: Path) -> None:
    """Missing parents are created, and the config records the path."""
    result = run_init(tmp_path, "--dir", "src/prompts")

    assert result.exit_code == 0
    assert (tmp_path / "src" / "prompts").is_dir()
    assert (
        load_config(tmp_path / "prompts.toml").prompts_dir
        == tmp_path / "src" / "prompts"
    )


def test_init_leaves_an_existing_directory_alone_and_does_not_claim_to_create_it(
    tmp_path: Path,
) -> None:
    """Its contents stay, and the output only mentions the config."""
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "keep.md").write_text("x")

    result = run_init(tmp_path)

    assert result.stdout == f"Created prompts.toml\n{SUGGESTION}"
    assert (tmp_path / "prompts" / "keep.md").read_text() == "x"


def test_init_refuses_to_overwrite_an_existing_config(tmp_path: Path) -> None:
    """A second run fails with E_CONFIG_EXISTS and changes nothing."""
    (tmp_path / "prompts.toml").write_text("keep me")

    result = run_init(tmp_path)

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr.startswith(
        "error[E_CONFIG_EXISTS]: prompts.toml already exists in "
    )
    assert "hint: use --force to overwrite it" in result.stderr
    assert (tmp_path / "prompts.toml").read_text() == "keep me"


def test_init_force_overwrites_the_config(tmp_path: Path) -> None:
    """--force replaces the file and says so."""
    (tmp_path / "prompts.toml").write_text("old")

    result = run_init(tmp_path, "--force", "--dir", "p")

    assert result.exit_code == 0
    assert result.stdout.startswith("Overwrote prompts.toml\n")
    assert (tmp_path / "prompts.toml").read_text() == render_config("p")


def test_init_rejects_a_directory_outside_the_project_and_writes_nothing(
    tmp_path: Path,
) -> None:
    """A path that climbs out is E_DIR_OUTSIDE_PROJECT, before anything is created."""
    result = run_init(tmp_path, "--dir", "../elsewhere")

    assert result.exit_code == 1
    assert result.stderr.startswith(
        "error[E_DIR_OUTSIDE_PROJECT]: init: dir '../elsewhere'"
    )
    assert list(tmp_path.iterdir()) == []


def test_init_dry_run_prints_the_plan_and_writes_nothing(tmp_path: Path) -> None:
    """--dry-run shows each file and folder and leaves the disk alone."""
    result = run_init(tmp_path, "--dir", "src/prompts", "--dry-run")

    assert result.exit_code == 0
    assert result.stdout == (
        "Planned changes:\n  create prompts.toml\n  create directory src/prompts\n"
    )
    assert list(tmp_path.iterdir()) == []


def test_init_dry_run_still_reports_a_refusal(tmp_path: Path) -> None:
    """A dry run that would fail says so, so it can be trusted."""
    (tmp_path / "prompts.toml").write_text("x")

    result = run_init(tmp_path, "--dry-run")

    assert result.exit_code == 1
    assert "E_CONFIG_EXISTS" in result.stderr


def test_init_quiet_prints_nothing_but_still_writes(tmp_path: Path) -> None:
    """-q suppresses the informational lines only."""
    result = run_init(tmp_path, "-q")

    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")
    assert (tmp_path / "prompts.toml").is_file()


def test_init_asks_for_the_directory_when_interactive(tmp_path: Path) -> None:
    """With a terminal and no --dir, the user is asked and the answer is used."""
    result = run_init(tmp_path, interactive=True, answers="src/prompts\n")

    assert result.exit_code == 0
    assert result.stdout.startswith("Prompts directory [prompts]: ")
    assert (tmp_path / "src" / "prompts").is_dir()


def test_init_accepts_the_default_when_the_answer_is_empty(tmp_path: Path) -> None:
    """Pressing enter keeps the default directory."""
    result = run_init(tmp_path, interactive=True, answers="\n")

    assert result.exit_code == 0
    assert (tmp_path / "prompts").is_dir()


def test_init_does_not_ask_when_dir_is_given(tmp_path: Path) -> None:
    """An explicit --dir needs no question, even on a terminal."""
    result = run_init(tmp_path, "--dir", "mine", interactive=True)

    assert "Prompts directory" not in result.stdout
    assert (tmp_path / "mine").is_dir()


def test_init_does_not_ask_with_no_input_or_without_a_terminal(tmp_path: Path) -> None:
    """Either --no-input or a piped stdin skips the question and uses the default."""
    for name in "abc":
        (tmp_path / name).mkdir()

    flagged = run_init(tmp_path / "a", "--no-input", interactive=True)
    piped = run_init(tmp_path / "b", interactive=False)
    variable = run_init(
        tmp_path / "c", interactive=True, environ={"PROMPTVERSE_NO_INPUT": "1"}
    )

    assert [r.exit_code for r in (flagged, piped, variable)] == [0, 0, 0]
    assert all("Prompts directory" not in r.stdout for r in (flagged, piped, variable))
    assert all((tmp_path / name / "prompts").is_dir() for name in "abc")


def test_init_notes_a_project_in_a_parent_folder(tmp_path: Path) -> None:
    """A config above means the new project is nested, which is allowed but noted."""
    (tmp_path / "prompts.toml").write_text(render_config("prompts"))
    inner = tmp_path / "inner"
    inner.mkdir()

    result = run_init(inner)

    assert result.exit_code == 0
    above = tmp_path / "prompts.toml"
    assert (
        result.stderr
        == f"note: {above} exists above, so this creates a nested project\n"
    )
    assert (inner / "prompts.toml").is_file()


def test_init_in_a_fresh_tree_has_no_nested_note(tmp_path: Path) -> None:
    """With no config anywhere above, stderr stays empty."""
    assert run_init(tmp_path).stderr == ""
