"""Tests for planning the seal of one version."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from builders import FIRST, SECOND, make_state, make_version

from promptverse.activation import plan_seal
from promptverse.errors import ErrorCode, PromptverseError
from promptverse.frontmatter import parse_document
from promptverse.hashing import compute_hash
from promptverse.model import Version, version_from_document
from promptverse.plan import WriteFile
from promptverse.template import TEMPLATE_BODY

NOW = datetime(2025, 12, 4, 16, 30, 0, tzinfo=UTC)


def sealed_version_from(plan_write: object) -> Version:
    """Parse the version file a single-write plan would produce."""
    assert isinstance(plan_write, WriteFile)
    document = parse_document(plan_write.content, "v.md")
    return version_from_document(plan_write.path.stem, document, "v.md")


def test_sealing_a_draft_writes_the_hash_and_time_and_does_not_touch_version() -> None:
    """Only the version file is written."""
    state = make_state(make_version(FIRST, None, body="Hello\n"))

    result = plan_seal(state, FIRST, NOW, force=False)

    assert (result.summary, result.changed) == (f"seal: {FIRST} (sealed)", True)
    assert len(result.plan.operations) == 1
    sealed = sealed_version_from(result.plan.operations[0])
    assert (sealed.sha256, sealed.sealed_at) == (
        compute_hash("Hello\n", None),
        "20251204T163000Z",
    )


def test_sealing_a_version_with_a_matching_seal_is_a_no_op() -> None:
    """Nothing is written."""
    state = make_state(make_version(FIRST, None, sealed=True))

    result = plan_seal(state, FIRST, NOW, force=False)

    assert (result.summary, result.changed, result.plan.operations) == (
        f"seal: {FIRST} is already sealed",
        False,
        (),
    )


@pytest.mark.parametrize("body", ["", TEMPLATE_BODY])
def test_sealing_an_empty_or_template_draft_is_refused_even_with_force(
    body: str,
) -> None:
    """The same draft checks as an upgrade."""
    state = make_state(make_version(FIRST, None, body=body))

    with pytest.raises(PromptverseError) as caught:
        plan_seal(state, FIRST, NOW, force=True)

    assert caught.value.code in (ErrorCode.EMPTY_BODY, ErrorCode.UNEDITED_TEMPLATE)


def test_sealing_an_unedited_copy_needs_force() -> None:
    """E_UNEDITED_COPY, then success with force."""
    state = make_state(
        make_version(FIRST, None, body="Same\n", sealed=True),
        make_version(SECOND, FIRST, body="Same\n"),
    )

    with pytest.raises(PromptverseError) as caught:
        plan_seal(state, SECOND, NOW, force=False)

    assert caught.value.code is ErrorCode.UNEDITED_COPY
    assert plan_seal(state, SECOND, NOW, force=True).changed is True


def tampered() -> Version:
    """Return a sealed version whose body was changed afterwards."""
    return replace(
        make_version(FIRST, None, body="Hello\n", sealed=True), body="Edited\n"
    )


def test_a_changed_seal_is_refused_without_force() -> None:
    """E_SEAL_MISMATCH, and nothing is written."""
    state = make_state(tampered())

    with pytest.raises(PromptverseError) as caught:
        plan_seal(state, FIRST, NOW, force=False)

    assert caught.value.code is ErrorCode.SEAL_MISMATCH


def test_force_recomputes_the_hash_and_resets_the_time() -> None:
    """The repaired file matches its content again."""
    state = make_state(tampered())

    result = plan_seal(state, FIRST, NOW, force=True)

    sealed = sealed_version_from(result.plan.operations[0])
    assert result.summary == f"seal: {FIRST} (re-sealed)"
    assert result.warnings == ()
    assert (sealed.sha256, sealed.sealed_at) == (
        compute_hash("Edited\n", None),
        "20251204T163000Z",
    )


def test_repairing_the_active_version_warns_that_the_live_prompt_changed() -> None:
    """The change takes effect immediately, so the user is told."""
    state = make_state(tampered(), active=FIRST)

    result = plan_seal(state, FIRST, NOW, force=True)

    assert result.warnings == (
        "the active version was changed, so the live prompt is different now",
    )
