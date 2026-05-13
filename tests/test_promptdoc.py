"""Tests for reading the front matter of PROMPT.md."""

import pytest

from promptverse.errors import ErrorCode, PromptverseError
from promptverse.promptdoc import parse_prompt_info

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
