"""Tests for reading the front matter of PROMPT.md."""

import pytest
from builders import FIRST, make_version

from promptverse.changelog import render_line, update_changelog
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.promptdoc import (
    PromptInfo,
    PromptInput,
    parse_input_option,
    parse_prompt_info,
    render_prompt_md,
)

SOURCE = "PROMPT.md"


def prompt_md(front_matter: str) -> str:
    """Wrap front matter lines into a PROMPT.md file with a short body."""
    return f"---\n{front_matter}---\n\nnotes\n"


def test_parse_prompt_info_reads_the_text_fields_and_outputs() -> None:
    """Name, purpose and outputs come through as written."""
    text = prompt_md(
        "name: user onboarding\npurpose: Asks questions.\n"
        "outputs:\n  - A JSON object\n  - A summary\n"
    )

    info = parse_prompt_info(text, SOURCE)

    assert (info.name, info.purpose, info.outputs) == (
        "user onboarding",
        "Asks questions.",
        ("A JSON object", "A summary"),
    )


def test_parse_prompt_info_treats_every_field_as_optional() -> None:
    """An empty block, or one with only a name, is fine."""
    empty = parse_prompt_info(prompt_md(""), SOURCE)
    named = parse_prompt_info(prompt_md("name: x\n"), SOURCE)

    assert (empty.name, empty.purpose, empty.outputs) == (None, None, ())
    assert (named.name, named.purpose) == ("x", None)


def test_parse_prompt_info_treats_a_field_with_no_value_as_absent() -> None:
    """A bare ``purpose:`` or ``outputs:`` is the same as leaving it out."""
    info = parse_prompt_info(prompt_md("purpose:\noutputs:\n"), SOURCE)

    assert (info.purpose, info.outputs) == (None, ())


def test_parse_prompt_info_keeps_unknown_keys_in_file_order() -> None:
    """Keys the tool does not know are reported, and inputs is not one of them."""
    info = parse_prompt_info(prompt_md("zebra: 1\ninputs: []\nowner: ana\n"), SOURCE)

    assert info.unknown_keys == ("zebra", "owner")


@pytest.mark.parametrize(
    ("front_matter", "problem"),
    [
        ("name: 5\n", "field 'name' must be text, not int"),
        ("purpose: [a]\n", "field 'purpose' must be text, not list"),
        ("outputs: text\n", "field 'outputs' must be a list of text values"),
        ("outputs: [1, 2]\n", "field 'outputs' must be a list of text values"),
    ],
)
def test_parse_prompt_info_rejects_fields_of_the_wrong_type(
    front_matter: str, problem: str
) -> None:
    """A known field with the wrong type is E_FIELD."""
    with pytest.raises(PromptverseError) as caught:
        parse_prompt_info(prompt_md(front_matter), SOURCE)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message == f"{SOURCE}: {problem}"


def test_parse_prompt_info_passes_front_matter_errors_through() -> None:
    """A file without the opening delimiter is E_FRONTMATTER."""
    with pytest.raises(PromptverseError) as caught:
        parse_prompt_info("name: x\n", SOURCE)

    assert caught.value.code is ErrorCode.FRONTMATTER


def test_parse_prompt_info_reads_inputs_with_and_without_descriptions() -> None:
    """Each input has a name, and a description when one is given."""
    text = prompt_md(
        "inputs:\n  - name: question\n    description: The next question\n"
        "  - name: tone\n"
    )

    assert parse_prompt_info(text, SOURCE).inputs == (
        PromptInput("question", "The next question"),
        PromptInput("tone", None),
    )


def test_parse_prompt_info_has_no_inputs_when_the_field_is_missing_or_empty() -> None:
    """Absent, empty and bare ``inputs:`` all mean none declared."""
    texts = [prompt_md(""), prompt_md("inputs: []\n"), prompt_md("inputs:\n")]

    assert [parse_prompt_info(text, SOURCE).inputs for text in texts] == [(), (), ()]


@pytest.mark.parametrize(
    ("front_matter", "problem"),
    [
        ("inputs: question\n", "field 'inputs' must be a list"),
        ("inputs:\n  - question\n", "field 'inputs[0]' must be a mapping with a name"),
        (
            "inputs:\n  - description: x\n",
            "field 'inputs[0].name' must be non-empty text",
        ),
        ("inputs:\n  - name: ''\n", "field 'inputs[0].name' must be non-empty text"),
        ("inputs:\n  - name: 3\n", "field 'inputs[0].name' must be non-empty text"),
        (
            "inputs:\n  - name: a\n  - name: b\n    description: [x]\n",
            "field 'inputs[1].description' must be text",
        ),
    ],
)
def test_parse_prompt_info_rejects_bad_inputs_and_names_the_entry(
    front_matter: str, problem: str
) -> None:
    """A wrong shape is E_FIELD, with the index of the offending entry."""
    with pytest.raises(PromptverseError) as caught:
        parse_prompt_info(prompt_md(front_matter), SOURCE)

    assert caught.value.code is ErrorCode.FIELD
    assert caught.value.message == f"{SOURCE}: {problem}"


ROOT_VERSION = make_version(FIRST, None)
FULL_INFO = PromptInfo(
    name="user onboarding",
    purpose="Asks the user questions.",
    inputs=(PromptInput("question", "The next question"), PromptInput("tone", None)),
    outputs=("A JSON object",),
    unknown_keys=(),
)


def test_render_prompt_md_writes_the_front_matter_then_the_changelog() -> None:
    """The documented layout, with the root's line between the markers."""
    assert render_prompt_md(FULL_INFO, [ROOT_VERSION]) == (
        "---\n"
        "name: user onboarding\n"
        "purpose: Asks the user questions.\n"
        "inputs:\n"
        "- name: question\n"
        "  description: The next question\n"
        "- name: tone\n"
        "outputs:\n"
        "- A JSON object\n"
        "---\n"
        "\n"
        "<!-- changelog:start -->\n"
        f"{render_line(ROOT_VERSION)}\n"
        "<!-- changelog:end -->\n"
    )


def test_render_prompt_md_reads_back_as_the_same_description() -> None:
    """What add writes is what validate parses."""
    text = render_prompt_md(FULL_INFO, [ROOT_VERSION])

    assert parse_prompt_info(text, SOURCE) == FULL_INFO


def test_render_prompt_md_leaves_out_empty_fields() -> None:
    """A prompt with only a name has a one line front matter."""
    info = PromptInfo("x", None, (), (), ())

    assert render_prompt_md(info, []).startswith("---\nname: x\n---\n\n")


def test_render_prompt_md_writes_an_empty_block_when_nothing_is_known() -> None:
    """No fields at all is still a valid file."""
    text = render_prompt_md(PromptInfo(None, None, (), (), ()), [])

    assert text.startswith("---\n---\n\n")
    assert parse_prompt_info(text, SOURCE) == PromptInfo(None, None, (), (), ())


def test_render_prompt_md_has_an_up_to_date_changelog() -> None:
    """Running sync on a fresh file would change nothing."""
    text = render_prompt_md(FULL_INFO, [ROOT_VERSION])

    assert update_changelog(text, [ROOT_VERSION], SOURCE) == text


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("question", PromptInput("question", None)),
        ("question:The next question", PromptInput("question", "The next question")),
        ("  question :  spaced out  ", PromptInput("question", "spaced out")),
        ("time: 12:30 pm", PromptInput("time", "12:30 pm")),
        ("empty:", PromptInput("empty", None)),
        ("_x1", PromptInput("_x1", None)),
    ],
)
def test_parse_input_option_splits_the_name_from_an_optional_description(
    typed: str, expected: PromptInput
) -> None:
    """Only the first colon splits, and spaces around the parts are dropped."""
    assert parse_input_option(typed) == expected


@pytest.mark.parametrize(
    "typed", ["", "   ", ":description only", "two words", "1abc", "a-b", "x.y"]
)
def test_parse_input_option_rejects_names_that_could_never_be_placeholders(
    typed: str,
) -> None:
    """The name must be a valid placeholder name."""
    with pytest.raises(ValueError, match="is not a valid input name"):
        parse_input_option(typed)
