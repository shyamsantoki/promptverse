"""Tests for versions and their front matter fields."""

from dataclasses import replace

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document, render_document
from promptverse.model import (
    Version,
    missing_fields,
    require_fields,
    version_from_document,
    version_to_document,
)

SOURCE = "20251130T190234Z.md"

COMPLETE = {"type": "fix", "message": "added example", "parent": "ROOT"}


def test_missing_fields_is_empty_when_all_are_present() -> None:
    """A complete header has nothing missing."""
    assert missing_fields(COMPLETE) == []


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({}, ["type", "message", "parent"]),
        ({"type": "fix"}, ["message", "parent"]),
        ({"parent": "ROOT", "type": "fix"}, ["message"]),
        ({"type": None, "message": "m", "parent": "ROOT"}, ["type"]),
        ({"type": "", "message": "m", "parent": "ROOT"}, []),
    ],
)
def test_missing_fields_lists_absent_and_null_fields_in_a_fixed_order(
    meta: dict[str, object], expected: list[str]
) -> None:
    """Absent and null fields are missing. An empty string is a bad value instead."""
    assert missing_fields(meta) == expected


def test_require_fields_accepts_a_complete_header() -> None:
    """Nothing is raised when every field is present."""
    require_fields(COMPLETE, SOURCE)


@pytest.mark.parametrize(
    ("meta", "message"),
    [
        ({}, "missing required fields: type, message, parent"),
        ({"type": "fix", "parent": "ROOT"}, "missing required field: message"),
        ({"message": "m"}, "missing required fields: type, parent"),
    ],
)
def test_require_fields_names_every_missing_field(
    meta: dict[str, object], message: str
) -> None:
    """The error lists all missing fields at once, with singular or plural wording."""
    with pytest.raises(PromptverseError) as caught:
        require_fields(meta, SOURCE)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.FIELD,
        f"{SOURCE}: {message}",
    )


def test_require_fields_includes_a_hint_about_the_front_matter() -> None:
    """The error tells the author where the fields belong."""
    with pytest.raises(PromptverseError) as caught:
        require_fields({}, SOURCE)

    assert caught.value.hints == (
        "a version file needs type, message and parent in its front matter",
    )


def test_an_empty_front_matter_block_reports_all_three_fields() -> None:
    """A version file with an empty block fails with the full list, as promised."""
    document = parse_document("---\n---\n\nbody", SOURCE)

    with pytest.raises(PromptverseError) as caught:
        require_fields(document.meta, SOURCE)

    assert caught.value.render() == (
        "error[E_FIELD]: 20251130T190234Z.md: "
        "missing required fields: type, message, parent\n"
        "  hint: a version file needs type, message and parent in its front matter"
    )


DRAFT = Version(
    id="20251201T101500Z",
    type="fix",
    message="added example",
    parent="20251130T190234Z",
    body="text\n",
)


def test_a_version_with_no_parent_is_the_root() -> None:
    """Only a version whose parent is None is a root."""
    assert replace(DRAFT, parent=None).is_root
    assert not DRAFT.is_root


def test_a_version_is_sealed_when_it_has_a_hash() -> None:
    """A draft has no hash, a sealed version does."""
    sealed = replace(DRAFT, sha256="a" * 64, sealed_at="20251204T163000Z")

    assert not DRAFT.is_sealed
    assert sealed.is_sealed


def test_a_version_defaults_to_no_config_and_no_extra_fields() -> None:
    """Optional fields start empty."""
    assert (DRAFT.config, DRAFT.extra) == (None, {})


TYPE_PROBLEM = "field 'type' must be lower case letters, digits, _ or -, "


def parse_version(text: str) -> Version:
    """Parse version file text the way the store will."""
    return version_from_document(
        "20251201T101500Z", parse_document(text, SOURCE), SOURCE
    )


def header(**fields: str) -> str:
    """Build a version file with the given front matter lines and a short body."""
    lines = "".join(f"{name}: {value}\n" for name, value in fields.items())
    return f"---\n{lines}---\n\nbody\n"


def test_version_from_document_reads_the_required_fields_and_body() -> None:
    """A complete header becomes a draft Version."""
    text = header(type="fix", message="added example", parent="20251130T190234Z")

    assert parse_version(text) == Version(
        id="20251201T101500Z",
        type="fix",
        message="added example",
        parent="20251130T190234Z",
        body="body\n",
    )


def test_version_from_document_maps_the_root_parent_to_none() -> None:
    """``parent: ROOT`` and ``type: initial`` make a root."""
    version = parse_version(
        header(type="initial", message="Initial version", parent="ROOT")
    )

    assert version.is_root
    assert version.parent is None


def test_version_from_document_reports_missing_fields_first() -> None:
    """Missing fields are listed before any value is checked."""
    with pytest.raises(PromptverseError) as caught:
        parse_version(header(type="fix"))

    assert caught.value.message == f"{SOURCE}: missing required fields: message, parent"


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        (
            {"type": "Fix"},
            "field 'type' must be lower case letters, digits, _ or -, not 'Fix'",
        ),
        (
            {"type": "1fix"},
            "field 'type' must be lower case letters, digits, _ or -, not '1fix'",
        ),
        ({"type": "a" * 25}, TYPE_PROBLEM + f"not '{'a' * 25}'"),
        ({"message": "'  '"}, "field 'message' must be one non-empty line"),
        ({"message": '"one\\ntwo"'}, "field 'message' must be one non-empty line"),
        ({"message": "x" * 201}, "field 'message' is 201 characters, the limit is 200"),
        ({"parent": "root"}, "field 'parent' must be ROOT or a version ID, not 'root'"),
        (
            {"parent": "20251139T190234Z"},
            "field 'parent' must be ROOT or a version ID, not '20251139T190234Z'",
        ),
        ({"type": "123"}, "field 'type' must be text, not int"),
        ({"message": "[a, b]"}, "field 'message' must be text, not list"),
    ],
)
def test_version_from_document_rejects_bad_required_values(
    fields: dict[str, str], problem: str
) -> None:
    """A wrong type or value raises E_FIELD naming the field and the file."""
    values = {"type": "fix", "message": "ok", "parent": "ROOT", **fields}

    with pytest.raises(PromptverseError) as caught:
        parse_version(header(**values))

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.FIELD,
        f"{SOURCE}: {problem}",
    )


def test_version_from_document_accepts_a_message_of_exactly_200_characters() -> None:
    """The limit is inclusive."""
    version = parse_version(header(type="fix", message="x" * 200, parent="ROOT"))

    assert len(version.message) == 200


def test_version_from_document_reads_the_config_mapping() -> None:
    """Settings are kept as written, nested values included."""
    text = (
        "---\ntype: fix\nmessage: m\nparent: ROOT\n"
        "config:\n  model: gpt-4o\n  stop: [a, b]\n---\n\nbody\n"
    )

    assert parse_version(text).config == {"model": "gpt-4o", "stop": ["a", "b"]}


@pytest.mark.parametrize("config_line", ["", "config:\n"])
def test_version_from_document_treats_a_missing_or_empty_config_as_none(
    config_line: str,
) -> None:
    """No settings, or a bare ``config:``, means None, not an empty mapping."""
    text = f"---\ntype: fix\nmessage: m\nparent: ROOT\n{config_line}---\n\nbody\n"

    assert parse_version(text).config is None


def test_version_from_document_rejects_a_config_that_is_not_a_mapping() -> None:
    """A list under ``config`` is a wrong type."""
    text = "---\ntype: fix\nmessage: m\nparent: ROOT\nconfig: [a, b]\n---\n\nbody\n"

    with pytest.raises(PromptverseError) as caught:
        parse_version(text)

    assert (
        caught.value.message == f"{SOURCE}: field 'config' must be a mapping, not list"
    )


def test_version_from_document_names_the_file_when_config_has_a_bad_value() -> None:
    """A date inside config raises E_CONFIG_VALUE with the file and the path."""
    text = (
        "---\ntype: fix\nmessage: m\nparent: ROOT\n"
        "config:\n  when: 2025-11-30\n---\n\nbody\n"
    )

    with pytest.raises(PromptverseError) as caught:
        parse_version(text)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.CONFIG_VALUE,
        f"{SOURCE}: config.when: date is not JSON compatible",
    )


DIGEST = "ab" * 32
SEALED_AT = "20251204T163000Z"


def sealed_text(**seal: str) -> str:
    """Build a version file whose front matter ends with the given seal fields."""
    lines = "".join(f"{name}: {value}\n" for name, value in seal.items())
    return f"---\ntype: fix\nmessage: m\nparent: ROOT\n{lines}---\n\nbody\n"


def test_version_from_document_reads_a_sealed_version() -> None:
    """Both seal fields load, and the version counts as sealed."""
    version = parse_version(sealed_text(sha256=DIGEST, sealed_at=SEALED_AT))

    assert (version.sha256, version.sealed_at, version.is_sealed) == (
        DIGEST,
        SEALED_AT,
        True,
    )


def test_version_from_document_reads_a_draft_without_seal_fields() -> None:
    """No seal fields means a draft."""
    version = parse_version(sealed_text())

    assert (version.sha256, version.sealed_at, version.is_sealed) == (None, None, False)


@pytest.mark.parametrize(
    ("seal", "message"),
    [
        ({"sha256": DIGEST}, "has sha256 but not sealed_at"),
        ({"sealed_at": SEALED_AT}, "has sealed_at but not sha256"),
    ],
)
def test_version_from_document_rejects_a_half_written_seal(
    seal: dict[str, str], message: str
) -> None:
    """Exactly one seal field raises E_SEAL_PARTIAL naming both."""
    with pytest.raises(PromptverseError) as caught:
        parse_version(sealed_text(**seal))

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.SEAL_PARTIAL,
        f"{SOURCE}: {message}",
    )


@pytest.mark.parametrize(
    ("seal", "problem"),
    [
        (
            {"sha256": "ABCD" * 16, "sealed_at": SEALED_AT},
            "field 'sha256' must be 64 lower case hex characters",
        ),
        (
            {"sha256": "ab" * 31, "sealed_at": SEALED_AT},
            "field 'sha256' must be 64 lower case hex characters",
        ),
        (
            {"sha256": "1" * 64, "sealed_at": SEALED_AT},
            "field 'sha256' must be text, not int",
        ),
        (
            {"sha256": DIGEST, "sealed_at": "yesterday"},
            "field 'sealed_at' must be a UTC timestamp like 20251130T190234Z, "
            "not 'yesterday'",
        ),
    ],
)
def test_version_from_document_rejects_bad_seal_values(
    seal: dict[str, str], problem: str
) -> None:
    """A malformed digest or timestamp raises E_FIELD."""
    with pytest.raises(PromptverseError) as caught:
        parse_version(sealed_text(**seal))

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.FIELD,
        f"{SOURCE}: {problem}",
    )


def test_version_from_document_keeps_unknown_fields_in_order() -> None:
    """Fields the tool does not know are preserved so a rewrite loses nothing."""
    text = (
        "---\nowner: ana\ntype: fix\nmessage: m\nparent: ROOT\n"
        "reviewed: true\n---\n\nbody\n"
    )

    assert list(parse_version(text).extra.items()) == [
        ("owner", "ana"),
        ("reviewed", True),
    ]


def test_version_from_document_has_no_extra_fields_for_a_plain_header() -> None:
    """Known fields never end up in ``extra``."""
    version = parse_version(sealed_text(sha256=DIGEST, sealed_at=SEALED_AT))

    assert version.extra == {}


SEALED_FILE = (
    "---\n"
    "type: fix\n"
    "message: added example to improve answer accuracy\n"
    "parent: 20251130T190234Z\n"
    "config:\n"
    "  model: gpt-4o\n"
    "  temperature: 0.2\n"
    f"sha256: {DIGEST}\n"
    f"sealed_at: {SEALED_AT}\n"
    "owner: ana\n"
    "---\n"
    "\n"
    "You are an onboarding assistant. Ask the user: ${question}\n"
)


def test_a_sealed_version_file_survives_a_read_and_write_byte_for_byte() -> None:
    """Reading then writing reproduces the file, including field order and extras."""
    version = parse_version(SEALED_FILE)

    assert render_document(version_to_document(version)) == SEALED_FILE


def test_version_to_document_writes_the_root_parent_as_root() -> None:
    """A parent of None is written as ``ROOT``."""
    root = replace(DRAFT, type="initial", parent=None)

    assert version_to_document(root).meta["parent"] == "ROOT"


def test_version_to_document_leaves_out_absent_optional_fields() -> None:
    """A draft with no config writes only the three required fields."""
    assert list(version_to_document(DRAFT).meta) == ["type", "message", "parent"]


def test_version_to_document_keeps_an_empty_config_mapping() -> None:
    """``config: {}`` is a value, so it is not dropped like a missing config."""
    assert version_to_document(replace(DRAFT, config={})).meta["config"] == {}
