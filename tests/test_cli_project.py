"""Tests for loading the project a command works on."""

from pathlib import Path

import pytest
from builders import make_environment

from promptverse.cli.project import load_project
from promptverse.config import render_config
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


def test_load_project_fails_with_a_hint_to_run_init_when_nothing_is_found(
    tmp_path: Path,
) -> None:
    """E_NO_CONFIG, with the init suggestion."""
    with pytest.raises(PromptverseError) as caught:
        load_project(make_environment(tmp_path), None)

    assert caught.value.code is ErrorCode.NO_CONFIG
    assert caught.value.hints == ("run: prompt init",)
