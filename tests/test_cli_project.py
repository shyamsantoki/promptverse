"""Tests for loading the project a command works on."""

from pathlib import Path

import click
import click.testing
import pytest
from builders import make_environment

from promptverse.cli.project import (
    choose_prompt,
    confirm,
    confirm_by_name,
    dry_run_text,
    emit_warning,
    load_project,
    load_prompt,
    require_name,
    require_option,
)
from promptverse.config import Config, load_config, render_config
from promptverse.errors import ErrorCode, PromptverseError


def test_load_project_finds_the_config_above_the_current_directory(
    tmp_path: Path,
) -> None:
    """Running from a subfolder still finds the project."""
    (tmp_path / "prompts.toml").write_text(render_config("src/prompts"))
    inner = tmp_path / "src" / "deep"
    inner.mkdir(parents=True)

    project = load_project(make_environment(inner), None)

    assert (project.root, project.prompts_dir) == (
        tmp_path,
        tmp_path / "src" / "prompts",
    )


def test_load_project_prefers_the_config_option_over_the_search(tmp_path: Path) -> None:
    """--config wins, and it is resolved from the current directory."""
    (tmp_path / "prompts.toml").write_text(render_config("a"))
    (tmp_path / "other.toml").write_text(render_config("b"))

    project = load_project(make_environment(tmp_path), Path("other.toml"))

    assert project.prompts_dir == tmp_path / "b"


def test_load_project_honors_the_environment_variable(tmp_path: Path) -> None:
    """PROMPTVERSE_CONFIG points at a config outside the search path."""
    (tmp_path / "elsewhere.toml").write_text(render_config("c"))
    env = make_environment(tmp_path, {"PROMPTVERSE_CONFIG": "elsewhere.toml"})

    assert load_project(env, None).prompts_dir == tmp_path / "c"


def test_load_project_refuses_a_dir_that_is_a_file(tmp_path: Path) -> None:
    """E_FIELD, instead of an empty project that fails at the first write."""
    (tmp_path / "prompts.toml").write_text(render_config("notes"))
    (tmp_path / "notes").write_text("not a folder\n")

    with pytest.raises(PromptverseError) as caught:
        load_project(make_environment(tmp_path), None)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message == (
        "prompts.toml: key 'dir' names a file, not a folder"
    )


def test_load_project_accepts_a_dir_that_does_not_exist_yet(tmp_path: Path) -> None:
    """The folder is created on the first add, so a missing one is fine."""
    (tmp_path / "prompts.toml").write_text(render_config("later"))

    assert load_project(make_environment(tmp_path), None).prompts_dir == (
        tmp_path / "later"
    )


def test_load_project_fails_with_a_hint_to_run_init_when_nothing_is_found(
    tmp_path: Path,
) -> None:
    """E_NO_CONFIG, with the init suggestion."""
    with pytest.raises(PromptverseError) as caught:
        load_project(make_environment(tmp_path), None)

    assert caught.value.code is ErrorCode.NO_CONFIG
    assert caught.value.hints == ("run: prompt init",)


def project_with(tmp_path: Path, *names: str) -> Config:
    """Create a project holding empty prompt directories with the given names."""
    (tmp_path / "prompts.toml").write_text(render_config("prompts"))
    for name in names:
        (tmp_path / "prompts" / name).mkdir(parents=True)
    (tmp_path / "prompts").mkdir(exist_ok=True)
    return load_config(tmp_path / "prompts.toml")


def test_choose_prompt_uses_the_name_option_without_looking_at_the_disk(
    tmp_path: Path,
) -> None:
    """--name is taken as given, and existence is checked later."""
    project = project_with(tmp_path)

    assert (
        choose_prompt(make_environment(tmp_path), project, "anything", False)
        == "anything"
    )


def test_choose_prompt_uses_the_only_prompt_on_a_terminal_and_says_so_on_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The note goes to stderr so stdout stays usable by scripts."""
    project = project_with(tmp_path, "onboarding")

    chosen = choose_prompt(
        make_environment(tmp_path, interactive=True), project, None, False
    )

    captured = capsys.readouterr()
    assert chosen == "onboarding"
    assert (captured.out, captured.err) == ("", "Using prompt 'onboarding'\n")


def test_choose_prompt_lists_the_names_when_several_exist(tmp_path: Path) -> None:
    """E_NAME_REQUIRED shows the choices."""
    project = project_with(tmp_path, "beta", "alpha")

    with pytest.raises(PromptverseError) as caught:
        choose_prompt(
            make_environment(tmp_path, interactive=True), project, None, False
        )

    assert caught.value.code is ErrorCode.NAME_REQUIRED
    assert caught.value.message == "missing required option --name"
    assert caught.value.hints == ("pass --name NAME", "prompts: alpha, beta")


@pytest.mark.parametrize("interactive", [False, True])
def test_choose_prompt_never_guesses_without_input_even_for_one_prompt(
    tmp_path: Path, interactive: bool
) -> None:
    """Non-interactive runs always need --name, which keeps scripts predictable."""
    project = project_with(tmp_path, "onboarding")
    env = make_environment(tmp_path, interactive=interactive)

    with pytest.raises(PromptverseError) as caught:
        choose_prompt(env, project, None, no_input=True)

    assert caught.value.hints[-1] == "prompts: onboarding"


def test_choose_prompt_suggests_add_when_there_are_no_prompts(tmp_path: Path) -> None:
    """An empty project points at the add command."""
    project = project_with(tmp_path)

    with pytest.raises(PromptverseError) as caught:
        choose_prompt(
            make_environment(tmp_path, interactive=True), project, None, False
        )

    assert caught.value.hints[-1] == "no prompts yet, run: prompt add"


def test_load_prompt_reads_the_chosen_prompt(tmp_path: Path) -> None:
    """The state carries the name and path of the prompt."""
    project = project_with(tmp_path, "onboarding")

    state = load_prompt(make_environment(tmp_path), project, "onboarding", False)

    assert (state.name, state.path) == (
        "onboarding",
        tmp_path / "prompts" / "onboarding",
    )


def test_load_prompt_reports_a_prompt_that_does_not_exist(tmp_path: Path) -> None:
    """E_PROMPT_NOT_FOUND lists the prompts that do."""
    project = project_with(tmp_path, "onboarding")

    with pytest.raises(PromptverseError) as caught:
        load_prompt(make_environment(tmp_path), project, "nope", False)

    assert caught.value.code is ErrorCode.PROMPT_NOT_FOUND
    assert caught.value.hints == ("existing prompts: onboarding",)


def test_require_option_returns_a_given_value_without_asking(tmp_path: Path) -> None:
    """A value from the command line is used as it is."""
    env = make_environment(tmp_path, interactive=True)

    assert require_option(env, "abc", "--version", "Version", False) == "abc"


def test_require_option_asks_on_a_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The question is shown and the answer used."""
    monkeypatch.setattr("click.prompt", lambda text, **_: f"answer to {text}")
    env = make_environment(tmp_path, interactive=True)

    assert (
        require_option(env, None, "--version", "Version", False) == "answer to Version"
    )


@pytest.mark.parametrize("interactive", [False, True])
def test_require_option_names_the_flag_when_it_cannot_ask(
    tmp_path: Path, interactive: bool
) -> None:
    """No terminal, or --no-input, gives E_MISSING_OPTION."""
    env = make_environment(tmp_path, interactive=interactive)

    with pytest.raises(PromptverseError) as caught:
        require_option(env, None, "--version", "Version", no_input=True)

    assert caught.value.code is ErrorCode.MISSING_OPTION
    assert caught.value.message == "missing required option --version"
    assert caught.value.hints == ("pass --version VALUE",)


def test_confirm_does_nothing_with_yes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """--yes skips the details and the question."""
    confirm(
        make_environment(tmp_path, interactive=True), True, False, ["a draft exists"]
    )

    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("interactive", [False, True])
def test_confirm_fails_without_a_terminal_or_with_no_input(
    tmp_path: Path, interactive: bool
) -> None:
    """A terminal with --no-input, or no terminal, cannot be asked."""
    env = make_environment(tmp_path, interactive=interactive)

    with pytest.raises(PromptverseError) as caught:
        confirm(env, False, interactive, ["a draft exists"])

    assert caught.value.code is ErrorCode.CONFIRMATION_REQUIRED
    assert caught.value.hints == ("a draft exists", "pass --yes to go ahead")


def test_confirm_proceeds_when_the_user_says_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The details go to stderr and a yes lets the command continue."""
    monkeypatch.setattr("click.confirm", lambda text, **_: True)

    confirm(
        make_environment(tmp_path, interactive=True), False, False, ["a draft exists"]
    )

    assert capsys.readouterr().err == "a draft exists\n"


def test_confirm_aborts_when_the_user_says_no(tmp_path: Path) -> None:
    """The default is no, and an empty answer declines."""
    runner = click.testing.CliRunner()

    @click.command()
    def sample() -> None:
        """Ask for confirmation in a throwaway command."""
        confirm(
            make_environment(tmp_path, interactive=True),
            False,
            False,
            ["a draft exists"],
        )
        click.echo("went ahead")

    declined = runner.invoke(sample, input="\n")

    assert declined.exit_code == 1
    assert "went ahead" not in declined.output


@pytest.mark.parametrize(
    ("text", "printed"),
    [
        ("plain note", "warning: plain note\n"),
        ("warning[W_NO_ACTIVE]: coded", "warning[W_NO_ACTIVE]: coded\n"),
        ("warning: already prefixed", "warning: already prefixed\n"),
    ],
)
def test_emit_warning_prefixes_plain_text_and_keeps_coded_text(
    capsys: pytest.CaptureFixture[str], text: str, printed: str
) -> None:
    """Both forms end up on stderr as a warning line."""
    emit_warning(text)

    assert capsys.readouterr().err == printed


def test_require_name_returns_a_given_name(tmp_path: Path) -> None:
    """A name from the command line is used as it is."""
    assert require_name(project_with(tmp_path), "bot") == "bot"


def test_require_name_never_guesses_even_for_a_single_prompt(tmp_path: Path) -> None:
    """E_NAME_REQUIRED lists the prompts, whatever the terminal."""
    project = project_with(tmp_path, "onboarding")

    with pytest.raises(PromptverseError) as caught:
        require_name(project, None)

    assert caught.value.code is ErrorCode.NAME_REQUIRED
    assert caught.value.hints == ("pass --name NAME", "prompts: onboarding")


def test_confirm_by_name_does_nothing_with_yes(tmp_path: Path) -> None:
    """--yes skips the question."""
    confirm_by_name(
        make_environment(tmp_path, interactive=True), True, False, "bot", ["x"]
    )


def test_confirm_by_name_fails_without_a_terminal_and_lists_the_details(
    tmp_path: Path,
) -> None:
    """E_CONFIRMATION_REQUIRED, with how to go ahead."""
    with pytest.raises(PromptverseError) as caught:
        confirm_by_name(make_environment(tmp_path), False, False, "bot", ["file a"])

    assert caught.value.code is ErrorCode.CONFIRMATION_REQUIRED
    assert caught.value.hints == ("file a", "pass --yes to go ahead")


@pytest.mark.parametrize(
    ("typed", "goes_ahead"), [("bot\n", True), ("Bot\n", False), ("\n", False)]
)
def test_confirm_by_name_needs_the_exact_name_on_a_terminal(
    tmp_path: Path, typed: str, goes_ahead: bool
) -> None:
    """Only the exact name lets the command continue."""
    env = make_environment(tmp_path, interactive=True)

    @click.command()
    def sample() -> None:
        """Ask for the name in a throwaway command."""
        confirm_by_name(env, False, False, "bot", ["file a"])
        click.echo("went ahead")

    result = click.testing.CliRunner().invoke(sample, input=typed)

    assert ("went ahead" in result.output) is goes_ahead
    assert (result.exit_code == 0) is goes_ahead


def test_dry_run_text_marks_the_summary_and_keeps_the_plan_below() -> None:
    """The past tense summary is marked, so a preview does not read as a result."""
    assert dry_run_text("destroyed bot", "Planned changes:\n  delete x") == (
        "(dry run) destroyed bot\nPlanned changes:\n  delete x"
    )
