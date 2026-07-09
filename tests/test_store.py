"""Tests for reading prompt directories and applying plans."""

from pathlib import Path

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.store import (
    EntryKind,
    classify_name,
    list_prompt_names,
    prompt_path,
    read_prompt,
    require_prompt_dir,
    scan_directory,
)


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("20251130T190234Z.md", EntryKind.VERSION),
        ("20240229T000000Z.md", EntryKind.VERSION),
        ("PROMPT.md", EntryKind.PROMPT_MD),
        ("VERSION", EntryKind.ACTIVE),
        ("TAGS", EntryKind.TAGS),
        (".promptverse-tmp-ab12cd34", EntryKind.TEMP),
        (".promptverse-bak-ab12cd34", EntryKind.TEMP),
        ("20251139T190234Z.md", EntryKind.BAD_VERSION_ID),
        ("20250230T000000Z.md", EntryKind.BAD_VERSION_ID),
        ("20251130T250000Z.md", EntryKind.BAD_VERSION_ID),
    ],
)
def test_classify_name_recognizes_the_files_of_a_prompt(
    name: str, kind: EntryKind
) -> None:
    """Known names, version files and look-alike IDs each get their own kind."""
    assert classify_name(name) is kind


@pytest.mark.parametrize(
    "name",
    [
        "notes.txt",
        "20251130T190234Z",
        "20251130T190234Z.txt",
        "20251130T190234Z.md.bak",
        "20251130T190234z.md",
        "2025113T190234Z.md",
        ".md",
        "prompt.md",
        "version",
        "TAGS.txt",
        ".promptverse-other",
        ".DS_Store",
        "",
    ],
)
def test_classify_name_treats_everything_else_as_stray(name: str) -> None:
    """Near misses and unrelated files are stray, so validate can warn about them."""
    assert classify_name(name) is EntryKind.STRAY


def test_prompt_path_joins_a_valid_name(tmp_path: Path) -> None:
    """The prompt directory is the prompts directory plus the name."""
    assert prompt_path(tmp_path, "onboarding") == tmp_path / "onboarding"


@pytest.mark.parametrize("name", ["../x", "a/b", "..", "", "Upper", "/etc"])
def test_prompt_path_rejects_a_bad_name_before_building_a_path(
    tmp_path: Path, name: str
) -> None:
    """Names that could climb or nest never reach the filesystem."""
    with pytest.raises(PromptverseError) as caught:
        prompt_path(tmp_path, name)

    assert caught.value.code is ErrorCode.BAD_NAME


def test_prompt_path_refuses_a_symlink_that_leaves_the_prompts_directory(
    tmp_path: Path,
) -> None:
    """A prompt directory that is a link to somewhere else is an escape."""
    prompts = tmp_path / "prompts"
    outside = tmp_path / "outside"
    prompts.mkdir()
    outside.mkdir()
    (prompts / "linked").symlink_to(outside, target_is_directory=True)

    with pytest.raises(PromptverseError) as caught:
        prompt_path(prompts, "linked")

    assert caught.value.code is ErrorCode.PATH_ESCAPE


def test_prompt_path_allows_a_directory_that_does_not_exist_yet(tmp_path: Path) -> None:
    """A new prompt has no directory until add creates it."""
    assert not prompt_path(tmp_path, "fresh").exists()


def test_list_prompt_names_is_empty_when_the_directory_is_missing(
    tmp_path: Path,
) -> None:
    """Before init creates the directory there are no prompts."""
    assert list_prompt_names(tmp_path / "missing") == []


def test_list_prompt_names_returns_only_valid_prompt_directories_sorted(
    tmp_path: Path,
) -> None:
    """Files, bad names, temp directories and outside links are left out."""
    prompts = tmp_path / "prompts"
    outside = tmp_path / "outside"
    for name in ("zeta", "alpha", "Upper", ".promptverse-tmp-ab12", "has space"):
        (prompts / name).mkdir(parents=True)
    outside.mkdir()
    (prompts / "notes.md").write_text("not a prompt")
    (prompts / "linked").symlink_to(outside, target_is_directory=True)

    assert list_prompt_names(prompts) == ["alpha", "zeta"]


def make_prompt_dir(tmp_path: Path) -> Path:
    """Create a prompt directory holding one of each kind of entry."""
    directory = tmp_path / "prompt"
    directory.mkdir()
    for name in (
        "20251201T101500Z.md",
        "20251130T190234Z.md",
        "20251139T190234Z.md",
        "PROMPT.md",
        "VERSION",
        "TAGS",
        ".promptverse-tmp-ab12",
        "notes.txt",
    ):
        (directory / name).write_text("x")
    return directory


def test_scan_directory_groups_entries_by_kind_in_order(tmp_path: Path) -> None:
    """Every known kind is found, and versions are sorted by ID."""
    scan = scan_directory(make_prompt_dir(tmp_path))

    assert scan[EntryKind.VERSION] == ("20251130T190234Z.md", "20251201T101500Z.md")
    assert scan[EntryKind.BAD_VERSION_ID] == ("20251139T190234Z.md",)
    assert scan[EntryKind.PROMPT_MD] == ("PROMPT.md",)
    assert scan[EntryKind.ACTIVE] == ("VERSION",)
    assert scan[EntryKind.TAGS] == ("TAGS",)
    assert scan[EntryKind.TEMP] == (".promptverse-tmp-ab12",)
    assert scan[EntryKind.STRAY] == ("notes.txt",)


def test_scan_directory_lists_every_kind_even_when_empty(tmp_path: Path) -> None:
    """An empty directory still has an entry per kind."""
    directory = tmp_path / "empty"
    directory.mkdir()

    assert set(scan_directory(directory)) == set(EntryKind)
    assert not any(scan_directory(directory).values())


def test_scan_directory_treats_a_subdirectory_as_stray(tmp_path: Path) -> None:
    """A directory named like a version file is not a version."""
    directory = tmp_path / "prompt"
    (directory / "20251130T190234Z.md").mkdir(parents=True)

    scan = scan_directory(directory)

    assert (scan[EntryKind.VERSION], scan[EntryKind.STRAY]) == (
        (),
        ("20251130T190234Z.md",),
    )


def test_scan_directory_treats_a_symlink_out_of_the_directory_as_stray(
    tmp_path: Path,
) -> None:
    """A link to a file elsewhere is never read as a version."""
    directory = tmp_path / "prompt"
    directory.mkdir()
    secret = tmp_path / "secret.md"
    secret.write_text("secret")
    (directory / "20251130T190234Z.md").symlink_to(secret)

    scan = scan_directory(directory)

    assert (scan[EntryKind.VERSION], scan[EntryKind.STRAY]) == (
        (),
        ("20251130T190234Z.md",),
    )


def test_scan_directory_follows_a_symlink_that_stays_inside(tmp_path: Path) -> None:
    """A link to another file in the same prompt directory is fine."""
    directory = tmp_path / "prompt"
    directory.mkdir()
    (directory / "real.txt").write_text("x")
    (directory / "VERSION").symlink_to(directory / "real.txt")

    assert scan_directory(directory)[EntryKind.ACTIVE] == ("VERSION",)


def test_scan_directory_treats_a_broken_symlink_as_stray(tmp_path: Path) -> None:
    """A link to nothing is not a file."""
    directory = tmp_path / "prompt"
    directory.mkdir()
    (directory / "TAGS").symlink_to(directory / "missing")

    scan = scan_directory(directory)

    assert (scan[EntryKind.TAGS], scan[EntryKind.STRAY]) == ((), ("TAGS",))


ROOT_ID = "20251130T190234Z"
CHILD_ID = "20251201T101500Z"
ROOT_TEXT = (
    "---\ntype: initial\nmessage: Initial version\nparent: ROOT\n---\n\nHello ${name}\n"
)
CHILD_TEXT = (
    "---\ntype: fix\nmessage: added example\n"
    f"parent: {ROOT_ID}\n---\n\nHello ${{name}}, hi\n"
)


def write_prompt(prompts: Path, name: str = "onboarding", **files: str) -> Path:
    """Create a prompt directory holding the given files, keyed by file name."""
    directory = prompts / name
    directory.mkdir(parents=True)
    for file_name, content in files.items():
        (directory / file_name.replace("__", ".")).write_text(content, encoding="utf-8")
    return directory


def full_prompt(prompts: Path) -> Path:
    """Create a prompt with two versions, an active pointer, a tag and a PROMPT.md."""
    return write_prompt(
        prompts,
        **{
            f"{ROOT_ID}__md": ROOT_TEXT,
            f"{CHILD_ID}__md": CHILD_TEXT,
            "VERSION": f"{ROOT_ID}\n",
            "TAGS": f"prod {ROOT_ID}\n",
            "PROMPT__md": "---\nname: onboarding\n---\n\nnotes\n",
        },
    )


def test_read_prompt_loads_versions_active_tags_and_prompt_md(tmp_path: Path) -> None:
    """Every part of a complete prompt directory is read."""
    directory = full_prompt(tmp_path)

    state = read_prompt(tmp_path, "onboarding")

    assert state.name == "onboarding"
    assert state.path == directory
    assert sorted(state.versions) == [ROOT_ID, CHILD_ID]
    assert state.versions[CHILD_ID].parent == ROOT_ID
    assert state.versions[CHILD_ID].body == "Hello ${name}, hi\n"
    assert state.active == ROOT_ID
    assert dict(state.tags) == {"prod": ROOT_ID}
    assert state.prompt_md == "---\nname: onboarding\n---\n\nnotes\n"
    assert (
        state.errors,
        state.bad_version_files,
        state.stale_files,
        state.stray_files,
    ) == (
        (),
        (),
        (),
        (),
    )


def test_read_prompt_uses_defaults_when_the_optional_files_are_missing(
    tmp_path: Path,
) -> None:
    """A prompt with only a version has no active version, tags or PROMPT.md."""
    write_prompt(tmp_path, **{f"{ROOT_ID}__md": ROOT_TEXT})

    state = read_prompt(tmp_path, "onboarding")

    assert (state.active, dict(state.tags), state.prompt_md) == (None, {}, None)


def test_read_prompt_treats_a_blank_version_file_as_no_active_version(
    tmp_path: Path,
) -> None:
    """A new prompt has an empty VERSION file."""
    write_prompt(tmp_path, **{f"{ROOT_ID}__md": ROOT_TEXT, "VERSION": ""})

    assert read_prompt(tmp_path, "onboarding").active is None


def test_read_prompt_drops_a_byte_order_mark(tmp_path: Path) -> None:
    """A version file saved with a BOM still loads."""
    write_prompt(tmp_path, **{f"{ROOT_ID}__md": "\ufeff" + ROOT_TEXT})

    state = read_prompt(tmp_path, "onboarding")

    assert state.errors == ()
    assert ROOT_ID in state.versions


def test_read_prompt_lists_the_existing_prompts_when_one_is_missing(
    tmp_path: Path,
) -> None:
    """The error helps the user find the right name."""
    write_prompt(tmp_path, "beta")
    write_prompt(tmp_path, "alpha")

    with pytest.raises(PromptverseError) as caught:
        read_prompt(tmp_path, "gamma")

    assert caught.value.code is ErrorCode.PROMPT_NOT_FOUND
    assert caught.value.message == "no prompt named 'gamma'"
    assert caught.value.hints == ("existing prompts: alpha, beta",)


def test_read_prompt_suggests_add_when_there_are_no_prompts(tmp_path: Path) -> None:
    """An empty project points at the add command."""
    with pytest.raises(PromptverseError) as caught:
        read_prompt(tmp_path, "gamma")

    assert caught.value.hints == ("no prompts yet, run: prompt add --name NAME",)


@pytest.mark.parametrize("name", ["../x", "a/b", "Upper"])
def test_read_prompt_rejects_an_unsafe_name_before_touching_disk(
    tmp_path: Path, name: str
) -> None:
    """A bad name is E_BAD_NAME, not a missing prompt."""
    with pytest.raises(PromptverseError) as caught:
        read_prompt(tmp_path, name)

    assert caught.value.code is ErrorCode.BAD_NAME


def test_a_broken_version_file_is_recorded_and_the_others_still_load(
    tmp_path: Path,
) -> None:
    """Front matter without the required fields becomes an error, not a crash."""
    write_prompt(
        tmp_path,
        **{
            f"{ROOT_ID}__md": ROOT_TEXT,
            f"{CHILD_ID}__md": "---\ntype: fix\n---\n\nbody\n",
        },
    )

    state = read_prompt(tmp_path, "onboarding")

    assert list(state.versions) == [ROOT_ID]
    assert [problem.error.message for problem in state.errors] == [
        f"{CHILD_ID}.md: missing required fields: message, parent"
    ]
    assert [problem.file for problem in state.errors] == [f"{CHILD_ID}.md"]


def test_a_version_file_that_is_not_utf8_is_recorded(tmp_path: Path) -> None:
    """Bytes that are not UTF-8 give an error that names the file."""
    directory = write_prompt(tmp_path, **{f"{ROOT_ID}__md": ROOT_TEXT})
    (directory / f"{CHILD_ID}.md").write_bytes(b"---\n\xff\xfe\n---\n")

    state = read_prompt(tmp_path, "onboarding")

    assert [problem.error.message for problem in state.errors] == [
        f"{CHILD_ID}.md: not valid UTF-8 text"
    ]


def test_a_malformed_tags_file_is_recorded_and_gives_no_tags(tmp_path: Path) -> None:
    """A bad TAGS line is an error, and no partial tags are used."""
    write_prompt(
        tmp_path, **{f"{ROOT_ID}__md": ROOT_TEXT, "TAGS": f"prod {ROOT_ID}\noops\n"}
    )

    state = read_prompt(tmp_path, "onboarding")

    assert dict(state.tags) == {}
    assert [problem.error.code for problem in state.errors] == [ErrorCode.TAGS_FORMAT]


def test_read_prompt_reports_bad_ids_stale_files_and_stray_files(
    tmp_path: Path,
) -> None:
    """Entries that are not part of the prompt are listed, not read."""
    write_prompt(
        tmp_path,
        **{
            f"{ROOT_ID}__md": ROOT_TEXT,
            "20251139T190234Z__md": "x",
            ".promptverse-tmp-ab12": "x",
            ".promptverse-bak-cd34": "x",
            "notes__txt": "x",
        },
    )

    state = read_prompt(tmp_path, "onboarding")

    assert state.bad_version_files == ("20251139T190234Z.md",)
    assert state.stale_files == (".promptverse-bak-cd34", ".promptverse-tmp-ab12")
    assert state.stray_files == ("notes.txt",)
    assert list(state.versions) == [ROOT_ID]


def test_ensure_loadable_passes_for_a_clean_prompt(tmp_path: Path) -> None:
    """Nothing is raised when everything loaded."""
    full_prompt(tmp_path)

    read_prompt(tmp_path, "onboarding").ensure_loadable()


def test_ensure_loadable_ignores_stale_and_stray_files(tmp_path: Path) -> None:
    """Leftovers only warn, so they never block a command."""
    write_prompt(
        tmp_path,
        **{
            f"{ROOT_ID}__md": ROOT_TEXT,
            ".promptverse-tmp-ab12": "x",
            "notes__txt": "x",
        },
    )

    read_prompt(tmp_path, "onboarding").ensure_loadable()


def test_ensure_loadable_raises_the_first_load_error(tmp_path: Path) -> None:
    """A broken version file blocks the command with its own error."""
    write_prompt(tmp_path, **{f"{ROOT_ID}__md": "no front matter"})

    with pytest.raises(PromptverseError) as caught:
        read_prompt(tmp_path, "onboarding").ensure_loadable()

    assert caught.value.code is ErrorCode.FRONTMATTER


def test_ensure_loadable_raises_for_a_file_with_an_impossible_date(
    tmp_path: Path,
) -> None:
    """A look-alike version file is E_BAD_VERSION_ID."""
    write_prompt(tmp_path, **{f"{ROOT_ID}__md": ROOT_TEXT, "20251139T190234Z__md": "x"})

    with pytest.raises(PromptverseError) as caught:
        read_prompt(tmp_path, "onboarding").ensure_loadable()

    assert caught.value.code is ErrorCode.BAD_VERSION_ID
    assert caught.value.message.startswith(
        "20251139T190234Z.md looks like a version file"
    )


def test_require_prompt_dir_returns_the_directory_without_reading_it(
    tmp_path: Path,
) -> None:
    """Even a directory full of unreadable files is found."""
    directory = write_prompt(
        tmp_path, "onboarding", **{"PROMPT__md": "not valid front matter"}
    )

    assert require_prompt_dir(tmp_path, "onboarding") == directory


def test_require_prompt_dir_lists_the_prompts_that_exist_when_one_is_missing(
    tmp_path: Path,
) -> None:
    """E_PROMPT_NOT_FOUND, with the same hint as read_prompt."""
    write_prompt(tmp_path, "alpha")

    with pytest.raises(PromptverseError) as caught:
        require_prompt_dir(tmp_path, "beta")

    assert caught.value.code is ErrorCode.PROMPT_NOT_FOUND
    assert caught.value.hints == ("existing prompts: alpha",)


def test_require_prompt_dir_rejects_an_unsafe_name(tmp_path: Path) -> None:
    """E_BAD_NAME, before any path is built."""
    with pytest.raises(PromptverseError) as caught:
        require_prompt_dir(tmp_path, "../x")

    assert caught.value.code is ErrorCode.BAD_NAME


def test_a_version_file_that_is_not_utf8_does_not_stop_the_other_files(
    tmp_path: Path,
) -> None:
    """VERSION and PROMPT.md that cannot be decoded are recorded, not raised."""
    directory = write_prompt(tmp_path, "onboarding", **{f"{ROOT_ID}__md": ROOT_TEXT})
    (directory / "VERSION").write_bytes(b"\xff\xfe")
    (directory / "PROMPT.md").write_bytes(b"\xff")

    state = read_prompt(tmp_path, "onboarding")

    assert (state.active, state.prompt_md) == (None, None)
    assert sorted((problem.file, problem.error.code) for problem in state.errors) == [
        ("PROMPT.md", ErrorCode.FRONTMATTER),
        ("VERSION", ErrorCode.FRONTMATTER),
    ]
    assert list(state.versions) == [ROOT_ID]
