"""Tests for front matter parsing and writing."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import (
    Document,
    parse_document,
    render_document,
    split_front_matter,
)
from promptverse.hashing import compute_hash

SOURCE = "20251130T190234Z.md"


@pytest.mark.parametrize(
    ("text", "yaml_text", "body"),
    [
        ("---\ntype: fix\n---\n\nHello\n", "type: fix", "Hello\n"),
        ("---\ntype: fix\n---\n\nno final newline", "type: fix", "no final newline"),
        ("---\ntype: fix\n---\n\n", "type: fix", ""),
        ("---\na: 1\nb: 2\n---\n\nline 1\nline 2\n", "a: 1\nb: 2", "line 1\nline 2\n"),
        ("---\n---\n\nbody", "", "body"),
    ],
)
def test_split_front_matter_returns_yaml_text_and_verbatim_body(
    text: str, yaml_text: str, body: str
) -> None:
    """The body is everything after the blank separator line."""
    assert split_front_matter(text, SOURCE) == (yaml_text, body)


def test_split_front_matter_keeps_delimiter_lines_inside_the_body() -> None:
    """Only the first closing delimiter ends the front matter."""
    text = "---\ntype: fix\n---\n\nbefore\n---\nafter\n---\n"

    assert split_front_matter(text, SOURCE) == (
        "type: fix",
        "before\n---\nafter\n---\n",
    )


def test_split_front_matter_keeps_blank_lines_at_the_start_of_the_body() -> None:
    """Only one blank line is the separator, the rest belongs to the body."""
    assert split_front_matter("---\na: 1\n---\n\n\n\nbody", SOURCE)[1] == "\n\nbody"


def test_split_front_matter_tolerates_trailing_spaces_on_the_closing_line() -> None:
    """``---   `` closes the front matter."""
    assert split_front_matter("---\na: 1\n---  \t\n\nbody", SOURCE) == ("a: 1", "body")


def test_split_front_matter_strips_a_leading_bom() -> None:
    """A byte order mark before the opening delimiter is ignored."""
    assert split_front_matter("\ufeff---\na: 1\n---\n\nbody", SOURCE) == (
        "a: 1",
        "body",
    )


def test_split_front_matter_gives_the_same_result_for_crlf_files() -> None:
    """Windows newlines are normalized before splitting."""
    lf_text = "---\na: 1\n---\n\nline 1\nline 2\n"

    assert split_front_matter(
        lf_text.replace("\n", "\r\n"), SOURCE
    ) == split_front_matter(lf_text, SOURCE)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "line 1 must be exactly '---'"),
        ("type: fix\n---\n\nbody", "line 1 must be exactly '---'"),
        ("--- \ntype: fix\n---\n\nbody", "line 1 must be exactly '---'"),
        ("\n---\ntype: fix\n---\n\nbody", "line 1 must be exactly '---'"),
        ("---\ntype: fix\n", "front matter is not closed by a '---' line"),
        ("---\ntype: fix\n----\n\nbody", "front matter is not closed by a '---' line"),
        ("---\ntype: fix\n---\nbody", "the line after the closing '---' must be empty"),
        ("---\ntype: fix\n---\n", "the line after the closing '---' must be empty"),
        ("---\ntype: fix\n---", "the line after the closing '---' must be empty"),
    ],
)
def test_split_front_matter_rejects_broken_files(text: str, reason: str) -> None:
    """Missing delimiters or separator raise E_FRONTMATTER naming the file."""
    with pytest.raises(PromptverseError) as caught:
        split_front_matter(text, SOURCE)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.FRONTMATTER,
        f"{SOURCE}: {reason}",
    )


def test_parse_document_reads_fields_and_body() -> None:
    """A version file parses into its fields and its body."""
    text = (
        "---\ntype: fix\nmessage: added an example\nparent: 20251130T190234Z\n"
        "config:\n  model: gpt-4o\n  temperature: 0.2\n---\n\nAsk: ${question}\n"
    )

    assert parse_document(text, SOURCE) == Document(
        meta={
            "type": "fix",
            "message": "added an example",
            "parent": "20251130T190234Z",
            "config": {"model": "gpt-4o", "temperature": 0.2},
        },
        body="Ask: ${question}\n",
    )


def test_parse_document_keeps_field_order() -> None:
    """Fields come back in the order they appear in the file."""
    document = parse_document("---\nz: 1\na: 2\nm: 3\n---\n\n", SOURCE)

    assert list(document.meta) == ["z", "a", "m"]


def test_parse_document_does_not_run_yaml_tags() -> None:
    """Python object tags are refused by safe_load instead of being executed."""
    text = "---\ntype: !!python/object/apply:os.getcwd []\n---\n\nbody"

    with pytest.raises(PromptverseError) as caught:
        parse_document(text, SOURCE)

    assert caught.value.code is ErrorCode.FRONTMATTER


@pytest.mark.parametrize(
    ("front_matter", "reason"),
    [
        ("- a\n- b", "front matter must be a mapping of fields"),
        ("just text", "front matter must be a mapping of fields"),
        ("no: 1", "field name False is not a string"),
        ("1: one", "field name 1 is not a string"),
    ],
)
def test_parse_document_rejects_front_matter_that_is_not_a_string_keyed_mapping(
    front_matter: str, reason: str
) -> None:
    """Lists, scalars and non-string keys raise E_FRONTMATTER."""
    with pytest.raises(PromptverseError) as caught:
        parse_document(f"---\n{front_matter}\n---\n\nbody", SOURCE)

    assert (caught.value.code, caught.value.message) == (
        ErrorCode.FRONTMATTER,
        f"{SOURCE}: {reason}",
    )


@pytest.mark.parametrize("front_matter", ["", "# nothing here yet", "\n\n"])
def test_parse_document_reads_an_empty_block_as_no_fields(front_matter: str) -> None:
    """An empty block, or one with only comments, has no fields and keeps the body."""
    document = parse_document(f"---\n{front_matter}\n---\n\nbody", SOURCE)

    assert document == Document(meta={}, body="body")


def test_parse_document_reports_yaml_syntax_errors() -> None:
    """Broken YAML raises E_FRONTMATTER and names the file."""
    with pytest.raises(PromptverseError) as caught:
        parse_document("---\nkey: [unclosed\n---\n\nbody", SOURCE)

    assert caught.value.code is ErrorCode.FRONTMATTER
    assert caught.value.message.startswith(f"{SOURCE}: front matter is not valid YAML")


def test_parse_document_passes_split_errors_through() -> None:
    """A missing separator is reported by the splitting step."""
    with pytest.raises(PromptverseError) as caught:
        parse_document("---\ntype: fix\n---\nbody", SOURCE)

    assert caught.value.code is ErrorCode.FRONTMATTER


VERSION_FILE = (
    "---\n"
    "type: fix\n"
    "message: added example to improve answer accuracy\n"
    "parent: 20251130T190234Z\n"
    "config:\n"
    "  model: gpt-4o\n"
    "  temperature: 0.2\n"
    "---\n"
    "\n"
    "You are an onboarding assistant. Ask the user: ${question}\n"
)


def test_render_document_writes_the_documented_layout() -> None:
    """Fields in block style, then the delimiter, a blank line and the body."""
    document = parse_document(VERSION_FILE, SOURCE)

    assert render_document(document) == VERSION_FILE


def test_render_document_keeps_the_given_field_order() -> None:
    """Fields are not sorted."""
    document = Document(meta={"z": 1, "a": 2}, body="x")

    assert render_document(document) == "---\nz: 1\na: 2\n---\n\nx"


def test_render_document_writes_non_ascii_text_unescaped() -> None:
    """Accented characters stay readable in the file."""
    document = Document(meta={"message": "caf\u00e9 \u2713"}, body="")

    assert "message: caf\u00e9 \u2713\n" in render_document(document)


def test_render_document_does_not_wrap_a_long_message() -> None:
    """A 200 character message stays on one line."""
    message = "word " * 39 + "end"
    document = Document(meta={"message": message}, body="")

    assert f"message: {message}\n" in render_document(document)


def test_render_document_quotes_text_that_yaml_would_misread() -> None:
    """A string such as ``yes`` or ``1.0`` survives a round trip as text."""
    document = Document(meta={"a": "yes", "b": "1.0", "c": "null"}, body="")

    assert parse_document(render_document(document), SOURCE) == document


def test_render_document_writes_lf_newlines_in_the_body() -> None:
    """A body with CRLF newlines is written with LF."""
    assert render_document(Document(meta={"a": 1}, body="x\r\ny\r\n")).endswith(
        "\n\nx\ny\n"
    )


@pytest.mark.parametrize(
    "body",
    [
        "",
        "plain\n",
        "no final newline",
        "\n\nleading blank lines\n",
        "before\n---\nafter\n---\n",
        "---\n",
        "trailing spaces   \n\n\n",
        "caf\u00e9 \u2713 ${name}\n",
    ],
)
def test_a_body_round_trips_unchanged_and_keeps_its_hash(body: str) -> None:
    """Writing then parsing gives the same body, so the seal still verifies."""
    document = Document(meta={"type": "fix", "config": {"model": "gpt-4o"}}, body=body)

    parsed = parse_document(render_document(document), SOURCE)

    assert parsed.body == body
    assert compute_hash(parsed.body, {"model": "gpt-4o"}) == compute_hash(
        body, {"model": "gpt-4o"}
    )


def test_a_sealed_version_round_trips_with_all_fields() -> None:
    """Seal fields are strings and come back unchanged."""
    document = Document(
        meta={
            "type": "initial",
            "message": "Initial version",
            "parent": "ROOT",
            "sha256": "1" * 64,
            "sealed_at": "20251204T163000Z",
        },
        body="text\n",
    )

    assert parse_document(render_document(document), SOURCE) == document


def test_render_document_writes_an_empty_block_for_no_fields() -> None:
    """No fields means nothing between the delimiters, not an empty mapping."""
    assert render_document(Document(meta={}, body="text\n")) == "---\n---\n\ntext\n"


def test_an_empty_block_written_by_render_document_reads_back_as_no_fields() -> None:
    """The empty block is accepted when it is read, so it round trips."""
    document = Document(meta={}, body="text\n")

    assert parse_document(render_document(document), SOURCE) == document
