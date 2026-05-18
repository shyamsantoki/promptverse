"""Tests that validate a prompt written to disk and read back."""

from pathlib import Path

from promptverse.changelog import END_MARKER, START_MARKER, update_changelog
from promptverse.frontmatter import render_document
from promptverse.hashing import compute_hash
from promptverse.model import Version, version_to_document
from promptverse.pointers import render_active, render_tags
from promptverse.store import read_prompt
from promptverse.validate import Problem, validate_prompt

FIRST = "20251130T190234Z"
SECOND = "20251201T101500Z"
SEALED_AT = "20251204T163000Z"
TEMPLATE = f"---\nname: onboarding\n---\n\n{START_MARKER}\n{END_MARKER}\n"


def sealed(version_id: str, parent: str | None, body: str) -> Version:
    """Build a sealed version with a correct hash."""
    return Version(
        id=version_id,
        type="initial" if parent is None else "fix",
        message="a change",
        parent=parent,
        body=body,
        sha256=compute_hash(body, None),
        sealed_at=SEALED_AT,
    )


def write_prompt(prompts: Path) -> Path:
    """Write a two-version prompt with VERSION, TAGS and a current changelog."""
    directory = prompts / "onboarding"
    directory.mkdir(parents=True)
    versions = [sealed(FIRST, None, "Hello\n"), sealed(SECOND, FIRST, "Hello again\n")]
    for version in versions:
        text = render_document(version_to_document(version))
        (directory / f"{version.id}.md").write_text(text, encoding="utf-8")
    (directory / "VERSION").write_text(render_active(SECOND), encoding="utf-8")
    (directory / "TAGS").write_text(render_tags({"prod": SECOND}), encoding="utf-8")
    changelog = update_changelog(TEMPLATE, versions, "PROMPT.md")
    assert changelog is not None
    (directory / "PROMPT.md").write_text(changelog, encoding="utf-8")
    return directory


def validate(prompts: Path) -> list[Problem]:
    """Read the prompt from disk and validate it."""
    return validate_prompt(read_prompt(prompts, "onboarding"))


def codes(problems: list[Problem]) -> list[str]:
    """List the codes of some problems, as text."""
    return [problem.code.value for problem in problems]


def test_a_prompt_written_by_the_tool_validates_clean(tmp_path: Path) -> None:
    """Everything the tool writes passes its own checks."""
    write_prompt(tmp_path)

    assert validate(tmp_path) == []


def test_editing_a_sealed_body_by_hand_fails_validation(tmp_path: Path) -> None:
    """A sealed version is locked by its hash, so a hand edit is caught."""
    directory = write_prompt(tmp_path)
    path = directory / f"{FIRST}.md"
    path.write_text(
        path.read_text().replace("Hello\n", "Hello there\n"), encoding="utf-8"
    )

    problems = validate(tmp_path)

    assert codes(problems) == ["E_SEAL_MISMATCH"]
    assert problems[0].path == f"onboarding/{FIRST}.md"


def test_deleting_the_active_version_file_is_reported(tmp_path: Path) -> None:
    """The pointer, the tag and the changelog all notice the missing file."""
    directory = write_prompt(tmp_path)
    (directory / f"{SECOND}.md").unlink()

    assert codes(validate(tmp_path)) == [
        "E_ACTIVE_MISSING",
        "E_TAG_MISSING",
        "W_CHANGELOG_STALE",
    ]


def test_a_leftover_temp_file_and_a_stray_file_are_only_warnings(
    tmp_path: Path,
) -> None:
    """They never make a command fail."""
    directory = write_prompt(tmp_path)
    (directory / ".promptverse-tmp-0001").write_text("x")
    (directory / "notes.txt").write_text("x")

    problems = validate(tmp_path)

    assert codes(problems) == ["W_STALE_TEMP", "W_STRAY_FILE"]
    assert {problem.severity.value for problem in problems} == {"warning"}


def test_a_file_with_broken_front_matter_is_reported_with_its_path(
    tmp_path: Path,
) -> None:
    """A version file that cannot be read becomes an error on that file."""
    directory = write_prompt(tmp_path)
    (directory / f"{SECOND}.md").write_text("no front matter here", encoding="utf-8")

    problems = validate(tmp_path)

    assert problems[0].code.value == "E_FRONTMATTER"
    assert problems[0].path == f"onboarding/{SECOND}.md"
