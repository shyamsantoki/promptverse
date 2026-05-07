"""Reading prompt directories from disk and applying plans to them."""

import re
from enum import StrEnum

from promptverse.ids import is_valid_id

PROMPT_FILE = "PROMPT.md"
ACTIVE_FILE = "VERSION"
TAGS_FILE = "TAGS"
VERSION_SUFFIX = ".md"
TEMP_PREFIXES = (".promptverse-tmp-", ".promptverse-bak-")

# The shape of an ID, without checking that it is a real date.
ID_SHAPE = re.compile(r"[0-9]{8}T[0-9]{6}Z")


class EntryKind(StrEnum):
    """What a file in a prompt directory is."""

    VERSION = "version"
    BAD_VERSION_ID = "bad_version_id"
    PROMPT_MD = "prompt_md"
    ACTIVE = "active"
    TAGS = "tags"
    TEMP = "temp"
    STRAY = "stray"


def classify_name(name: str) -> EntryKind:
    """Say what a file name in a prompt directory stands for.

    Args:
        name: The bare file name.

    Returns:
        ``VERSION`` for a valid ID plus ``.md``, ``BAD_VERSION_ID`` for a name
        shaped like one whose date is impossible, the three known files, ``TEMP``
        for leftovers of an interrupted write, and ``STRAY`` for anything else.
    """
    known = {
        PROMPT_FILE: EntryKind.PROMPT_MD,
        ACTIVE_FILE: EntryKind.ACTIVE,
        TAGS_FILE: EntryKind.TAGS,
    }
    if name in known:
        return known[name]
    if name.startswith(TEMP_PREFIXES):
        return EntryKind.TEMP
    stem = name.removesuffix(VERSION_SUFFIX)
    if stem != name and ID_SHAPE.fullmatch(stem):
        return EntryKind.VERSION if is_valid_id(stem) else EntryKind.BAD_VERSION_ID
    return EntryKind.STRAY
