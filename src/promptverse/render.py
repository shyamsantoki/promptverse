"""Turning loaded prompts into the text and JSON the read commands print."""

import codecs
import difflib
import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from pathlib import Path

from promptverse.graph import Graph, build_graph, children, heads
from promptverse.graphlog import layout
from promptverse.ids import parse_id
from promptverse.model import Version
from promptverse.plan import show_path
from promptverse.store import VERSION_SUFFIX, PromptState

TIME_FORMAT = "%Y-%m-%d %H:%M"
OFFSET_DIGITS = 3


def format_time(moment: datetime, zone: tzinfo | None = None) -> str:
    """Show a point in time the way the commands print it.

    Args:
        moment: A timezone-aware datetime.
        zone: The zone to show it in, or None for UTC.

    Returns:
        ``YYYY-MM-DD HH:MM UTC``, or with a zone ``YYYY-MM-DD HH:MM`` and the
        numeric offset such as ``+01:00``.
    """
    if zone is None:
        return f"{moment.astimezone(UTC).strftime(TIME_FORMAT)} UTC"
    local = moment.astimezone(zone)
    hours, minutes = (
        local.strftime("%z")[:OFFSET_DIGITS],
        local.strftime("%z")[OFFSET_DIGITS:],
    )
    return f"{local.strftime(TIME_FORMAT)} {hours}:{minutes}"


def format_id_time(version_id: str, zone: tzinfo | None = None) -> str:
    """Show the creation time that a version ID encodes.

    Args:
        version_id: A valid version ID.
        zone: The zone to show it in, or None for UTC.

    Returns:
        The time in the format of ``format_time``.
    """
    return format_time(parse_id(version_id), zone)


@dataclass(frozen=True)
class Glyphs:
    """The characters that draw the version tree.

    Attributes:
        branch: The prefix of a child that has later siblings.
        last: The prefix of the last child.
        pipe: The continuation under a branch.
        space: The continuation under the last child.
        active: The marker for the active version.
    """

    branch: str
    last: str
    pipe: str
    space: str
    active: str


UNICODE_GLYPHS = Glyphs(
    "\u251c\u2500\u2500 ", "\u2514\u2500\u2500 ", "\u2502   ", "    ", "\u25c0 active"
)
ASCII_GLYPHS = Glyphs("+-- ", "+-- ", "|   ", "    ", "<- active")

NO_ACTIVE_TEXT = "none (run: prompt upgrade)"


def choose_glyphs(force_ascii: bool, encoding: str | None) -> Glyphs:
    """Pick the characters the tree is drawn with.

    Args:
        force_ascii: True if the user passed ``--ascii``.
        encoding: The encoding of standard output, which may be None or unknown.

    Returns:
        The unicode glyphs only when stdout is UTF-8, otherwise the ASCII ones, so
        the tree never breaks on a terminal that cannot show box characters.
    """
    if force_ascii or not encoding:
        return ASCII_GLYPHS
    try:
        is_utf8 = codecs.lookup(encoding).name == "utf-8"
    except LookupError:
        return ASCII_GLYPHS
    return UNICODE_GLYPHS if is_utf8 else ASCII_GLYPHS


def tree_order(graph: Graph, glyphs: Glyphs) -> list[tuple[str, str]]:
    """List the versions in the order the tree is drawn, with their line prefixes.

    Roots come first, and a version whose parent is missing is drawn as a root so
    that nothing vanishes. Versions caught in a parent cycle have no way in and
    are left out, which ``validate`` reports. The walk is iterative, so a long
    chain of versions cannot hit the recursion limit.

    Args:
        graph: The versions of one prompt.
        glyphs: The characters to draw with.

    Returns:
        ``(prefix, version_id)`` pairs, children in ascending ID order.
    """
    known = graph.versions
    tops = sorted(
        v.id for v in known.values() if v.parent is None or v.parent not in known
    )
    order: list[tuple[str, str]] = []
    seen: set[str] = set()
    pending = [(version_id, "", "") for version_id in reversed(tops)]
    while pending:
        version_id, line, below = pending.pop()
        if version_id in seen:
            continue
        seen.add(version_id)
        order.append((line, version_id))
        kids = children(graph, version_id)
        for index in reversed(range(len(kids))):
            is_last = index == len(kids) - 1
            branch = glyphs.last if is_last else glyphs.branch
            continuation = glyphs.space if is_last else glyphs.pipe
            pending.append((kids[index], below + branch, below + continuation))
    return order


def _label(version: Version) -> str:
    """Write the part of a row that names a version.

    Args:
        version: The version to describe.

    Returns:
        ``<id>  [<type>] <message>``.
    """
    return f"{version.id}  [{version.type}] {version.message}"


def _status(version: Version, zone: tzinfo | None) -> str:
    """Say whether a version is a draft or when it was sealed.

    Args:
        version: The version to describe.
        zone: The zone to show the time in, or None for UTC.

    Returns:
        ``draft`` or ``sealed <time>``.
    """
    if version.sealed_at is None:
        return "draft"
    return f"sealed {format_id_time(version.sealed_at, zone)}"


def _markers(
    state: PromptState, version_id: str, head_ids: set[str], glyphs: Glyphs
) -> str:
    """Build the markers shown after a version's status.

    Args:
        state: The prompt as read from disk.
        version_id: The version the row is for.
        head_ids: The IDs of every branch tip.
        glyphs: The characters to draw with, which include the active marker.

    Returns:
        ``(head)``, ``(tag: a, b)`` and the active marker, in that order, separated
        by single spaces. Empty if none apply.
    """
    parts = []
    if version_id in head_ids:
        parts.append("(head)")
    names = sorted(tag for tag, target in state.tags.items() if target == version_id)
    if names:
        parts.append(f"(tag: {', '.join(names)})")
    if version_id == state.active:
        parts.append(glyphs.active)
    return " ".join(parts)


def _details(
    state: PromptState, version_id: str, zone: tzinfo | None, base: Path
) -> list[str]:
    """Build the extra cells of ``log --long``.

    Args:
        state: The prompt as read from disk.
        version_id: The version the row is for.
        zone: The zone to show the time in, or None for UTC.
        base: The folder the file path is shown relative to.

    Returns:
        The creation time, taken from the ID, and the path of the version file.
    """
    path = state.path / f"{version_id}{VERSION_SUFFIX}"
    return [f"created {format_id_time(version_id, zone)}", show_path(path, base)]


def render_tree(
    state: PromptState,
    zone: tzinfo | None = None,
    glyphs: Glyphs = UNICODE_GLYPHS,
    *,
    long: bool = False,
    base: Path | None = None,
) -> str:
    """Draw the version tree of a prompt.

    Args:
        state: The prompt as read from disk.
        zone: The zone to show times in, or None for UTC.
        glyphs: The characters to draw with.
        long: Whether to add each version's creation time and file path.
        base: The folder paths are shown relative to. Defaults to the folder that
            holds the prompt directories.

    Returns:
        A header line, a blank line, then one line per version with its ID, type,
        message and status aligned in columns, followed by its markers.
    """
    active = state.active or NO_ACTIVE_TEXT
    header = f"{state.name}   active: {active}"
    graph = build_graph(state.versions.values())
    order = tree_order(graph, glyphs)
    if not order:
        return header
    head_ids = set(heads(graph))
    lefts = [
        f"{prefix}{_label(state.versions[version_id])}" for prefix, version_id in order
    ]
    width = max(len(left) for left in lefts)
    rows = []
    for left, (_, version_id) in zip(lefts, order, strict=True):
        cells = [left.ljust(width), _status(state.versions[version_id], zone)]
        markers = _markers(state, version_id, head_ids, glyphs)
        if markers:
            cells.append(markers)
        if long:
            cells.extend(_details(state, version_id, zone, base or state.path.parent))
        rows.append("  ".join(cells))
    return "\n".join([header, "", *rows])


def _decorations(state: PromptState, version_id: str, head_ids: set[str]) -> str:
    """Build the decoration after a version's ID in the graph log.

    Args:
        state: The prompt as read from disk.
        version_id: The version the row is for.
        head_ids: The IDs of every branch tip.

    Returns:
        `` (active, head, tag: a, tag: b)`` with a leading space, listing the
        markers that apply in that order, or an empty string if none do.
    """
    marks = []
    if version_id == state.active:
        marks.append("active")
    if version_id in head_ids:
        marks.append("head")
    marks += [
        f"tag: {tag}"
        for tag in sorted(
            tag for tag, target in state.tags.items() if target == version_id
        )
    ]
    return f" ({', '.join(marks)})" if marks else ""


def render_graph(
    state: PromptState,
    zone: tzinfo | None = None,
    *,
    long: bool = False,
    base: Path | None = None,
) -> str:
    """Draw the versions of a prompt as a git style graph, newest first.

    Args:
        state: The prompt as read from disk.
        zone: The zone to show times in, or None for UTC.
        long: Whether to add each version's state, creation time and file path.
        base: The folder paths are shown relative to. Defaults to the folder that
            holds the prompt directories.

    Returns:
        A header line, a blank line, then the rails with one line per version:
        ``<id> (markers) [<type>] <message>``. Join lines carry rails only.
    """
    active = state.active or NO_ACTIVE_TEXT
    header = f"{state.name}   active: {active}"
    graph = build_graph(state.versions.values())
    rows = layout(graph)
    if not rows:
        return header
    head_ids = set(heads(graph))
    width = max(len(row.rails) for row in rows)
    labels = {}
    for row in rows:
        if row.version_id:
            text = _graph_label(state, row.version_id, head_ids)
            labels[row.version_id] = f"{row.rails.ljust(width)}  {text}"
    pad = max(len(label) for label in labels.values())
    lines = []
    for row in rows:
        if row.version_id is None:
            lines.append(row.rails)
            continue
        cells = [labels[row.version_id].ljust(pad)]
        if long:
            cells.append(_status(state.versions[row.version_id], zone))
            cells.extend(
                _details(state, row.version_id, zone, base or state.path.parent)
            )
        lines.append("  ".join(cells).rstrip())
    return "\n".join([header, "", *lines])


def _graph_label(state: PromptState, version_id: str, head_ids: set[str]) -> str:
    """Write the part of a graph row that names a version.

    Args:
        state: The prompt as read from disk.
        version_id: The version the row is for.
        head_ids: The IDs of every branch tip.

    Returns:
        ``<id> (markers) [<type>] <message>``.
    """
    version = state.versions[version_id]
    marks = _decorations(state, version_id, head_ids)
    return f"{version_id}{marks} [{version.type}] {version.message}"


def log_to_json(state: PromptState) -> dict[str, object]:
    """Build the ``log --json`` document.

    Args:
        state: The prompt as read from disk.

    Returns:
        ``name``, ``active`` and ``versions``. Each version has ``id``, ``parent``
        (None for a root), ``type``, ``message``, ``sealed``, ``sealed_at``, ``tags``,
        ``is_head``, ``is_active`` and ``children``. Versions, tags and children are
        all in ascending order.
    """
    graph = build_graph(state.versions.values())
    versions = []
    for version_id in sorted(state.versions):
        version = state.versions[version_id]
        kids = children(graph, version_id)
        versions.append(
            {
                "id": version_id,
                "parent": version.parent,
                "type": version.type,
                "message": version.message,
                "sealed": version.is_sealed,
                "sealed_at": version.sealed_at,
                "tags": sorted(
                    tag for tag, target in state.tags.items() if target == version_id
                ),
                "is_head": not kids,
                "is_active": version_id == state.active,
                "children": list(kids),
            }
        )
    return {"name": state.name, "active": state.active, "versions": versions}


@dataclass(frozen=True)
class PromptSummary:
    """One row of ``prompt list``.

    Attributes:
        name: The prompt name.
        active: The active version ID, or None.
        versions: How many versions loaded.
        drafts: How many of them are drafts.
        heads: How many branch tips there are.
        updated: The ID of the newest version, or None for an empty prompt.
    """

    name: str
    active: str | None
    versions: int
    drafts: int
    heads: int
    updated: str | None


def summarize(state: PromptState) -> PromptSummary:
    """Count what ``prompt list`` shows for one prompt.

    Args:
        state: The prompt as read from disk.

    Returns:
        The counts, with ``updated`` taken from the newest version ID.
    """
    versions = state.versions.values()
    return PromptSummary(
        name=state.name,
        active=state.active,
        versions=len(state.versions),
        drafts=sum(1 for version in versions if not version.is_sealed),
        heads=len(heads(build_graph(versions))),
        updated=max(state.versions, default=None),
    )


LIST_HEADERS = ("NAME", "ACTIVE", "VERSIONS", "DRAFTS", "HEADS", "UPDATED")
LIST_NUMBER_COLUMNS = frozenset({2, 3, 4})
NO_PROMPTS_TEXT = "No prompts yet. Run: prompt add --name NAME"
NONE_TEXT = "none"
BLANK_CELL = "-"


def render_table(
    headers: Sequence[str], rows: Sequence[Sequence[str]], right: Collection[int] = ()
) -> str:
    """Lay out rows in columns separated by two spaces.

    Args:
        headers: The column titles.
        rows: The cells of each row, as many per row as there are headers.
        right: Indexes of the columns to align to the right.

    Returns:
        The header line and one line per row, with no trailing spaces.
    """
    widths = [
        max(len(cell) for cell in column) for column in zip(headers, *rows, strict=True)
    ]
    lines = []
    for cells in (headers, *rows):
        padded = [
            cell.rjust(width) if index in right else cell.ljust(width)
            for index, (cell, width) in enumerate(zip(cells, widths, strict=True))
        ]
        lines.append("  ".join(padded).rstrip())
    return "\n".join(lines)


def render_list(summaries: Sequence[PromptSummary], zone: tzinfo | None = None) -> str:
    """Draw the table printed by ``prompt list``.

    Args:
        summaries: One summary per prompt, in any order.
        zone: The zone to show update times in, or None for UTC.

    Returns:
        A table sorted by name, or a hint to run ``prompt add`` when there are none.
    """
    if not summaries:
        return NO_PROMPTS_TEXT
    rows = [
        [
            summary.name,
            summary.active or NONE_TEXT,
            str(summary.versions),
            str(summary.drafts),
            str(summary.heads),
            format_id_time(summary.updated, zone) if summary.updated else BLANK_CELL,
        ]
        for summary in sorted(summaries, key=lambda summary: summary.name)
    ]
    return render_table(LIST_HEADERS, rows, LIST_NUMBER_COLUMNS)


def list_to_json(summaries: Sequence[PromptSummary]) -> list[dict[str, object]]:
    """Build the ``list --json`` document.

    Args:
        summaries: One summary per prompt, in any order.

    Returns:
        An entry per prompt sorted by name, with ``name``, ``active``, ``versions``,
        ``drafts``, ``heads`` and ``updated``, which is a version ID or None.
    """
    return [
        {
            "name": summary.name,
            "active": summary.active,
            "versions": summary.versions,
            "drafts": summary.drafts,
            "heads": summary.heads,
            "updated": summary.updated,
        }
        for summary in sorted(summaries, key=lambda summary: summary.name)
    ]


NO_VERSIONS_TEXT = "No versions."


def render_heads(state: PromptState) -> str:
    """Draw the list printed by ``prompt heads``.

    Args:
        state: The prompt as read from disk.

    Returns:
        One line per branch tip in ascending ID order, with its type and message,
        whether it is a draft or sealed, and ``(active)`` where it applies.
    """
    head_ids = heads(build_graph(state.versions.values()))
    if not head_ids:
        return NO_VERSIONS_TEXT
    lefts = [_label(state.versions[version_id]) for version_id in head_ids]
    width = max(len(left) for left in lefts)
    lines = []
    for left, version_id in zip(lefts, head_ids, strict=True):
        status = "sealed" if state.versions[version_id].is_sealed else "draft"
        marker = " (active)" if version_id == state.active else ""
        lines.append(f"{left.ljust(width)}  {status}{marker}")
    return "\n".join(lines)


def heads_to_json(state: PromptState) -> list[dict[str, object]]:
    """Build the ``heads --json`` document.

    Args:
        state: The prompt as read from disk.

    Returns:
        An entry per branch tip in ascending ID order, with ``id``, ``type``,
        ``message``, ``sealed``, ``sealed_at`` and ``active``.
    """
    tips = (
        state.versions[version_id]
        for version_id in heads(build_graph(state.versions.values()))
    )
    return [
        {
            "id": version.id,
            "type": version.type,
            "message": version.message,
            "sealed": version.is_sealed,
            "sealed_at": version.sealed_at,
            "active": version.id == state.active,
        }
        for version in tips
    ]


NO_TAGS_TEXT = "No tags."
MISSING_VERSION_TEXT = "(version missing)"


def render_tag_list(state: PromptState) -> str:
    """Draw the list printed by ``prompt tag list``.

    Args:
        state: The prompt as read from disk.

    Returns:
        One line per tag, sorted by tag, with the version ID and the version's type
        and message. A tag whose version does not exist says so.
    """
    if not state.tags:
        return NO_TAGS_TEXT
    width = max(len(tag) for tag in state.tags)
    lines = []
    for tag in sorted(state.tags):
        version = state.versions.get(state.tags[tag])
        detail = (
            f"[{version.type}] {version.message}" if version else MISSING_VERSION_TEXT
        )
        lines.append(f"{tag.ljust(width)}  {state.tags[tag]}  {detail}")
    return "\n".join(lines)


def tag_list_to_json(state: PromptState) -> list[dict[str, str]]:
    """Build the ``tag list --json`` document.

    Args:
        state: The prompt as read from disk.

    Returns:
        An entry per tag sorted by tag, with ``tag`` and ``version``.
    """
    return [{"tag": tag, "version": state.tags[tag]} for tag in sorted(state.tags)]


DIFF_CONTEXT = 3
NO_NEWLINE_MARK = "\\ No newline at end of file"

# Only a line feed ends a line. str.splitlines would also split on form feeds and
# other separators that can legitimately appear inside a prompt.
LINE_PATTERN = re.compile(r"[^\n]*\n|[^\n]+")


def body_diff(old: Version, new: Version) -> list[str]:
    """Compare two bodies as a unified diff with three lines of context.

    Args:
        old: The version the diff starts from.
        new: The version the diff goes to.

    Returns:
        The diff lines without line feeds, starting with ``--- a/<id>`` and
        ``+++ b/<id>``. A body that does not end in a newline is flagged the way
        git does. Empty when the bodies are equal.
    """
    raw = difflib.unified_diff(
        LINE_PATTERN.findall(old.body),
        LINE_PATTERN.findall(new.body),
        fromfile=f"a/{old.id}",
        tofile=f"b/{new.id}",
        n=DIFF_CONTEXT,
    )
    lines: list[str] = []
    for line in raw:
        if line.endswith("\n"):
            lines.append(line[:-1])
        else:
            lines.extend([line, NO_NEWLINE_MARK])
    return lines


def _show_value(value: object) -> str:
    """Write a config value as JSON, so strings are quoted and numbers are not.

    Args:
        value: A JSON compatible value.

    Returns:
        The JSON text of the value.
    """
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def config_changes(
    old: Mapping[str, object] | None, new: Mapping[str, object] | None
) -> list[str]:
    """List how the config changed, one line per top-level key.

    Values are compared as JSON, so ``1`` and ``true`` are different.

    Args:
        old: The earlier config, or None for none.
        new: The later config, or None for none.

    Returns:
        Lines like ``~ temperature: 0.2 -> 0.4``, ``+ max_tokens: 1024`` and
        ``- seed: 1``, sorted by key. Empty when nothing changed.
    """
    before, after = old or {}, new or {}
    lines = []
    for key in sorted(before.keys() | after.keys()):
        if key not in before:
            lines.append(f"+ {key}: {_show_value(after[key])}")
        elif key not in after:
            lines.append(f"- {key}: {_show_value(before[key])}")
        elif _show_value(before[key]) != _show_value(after[key]):
            lines.append(
                f"~ {key}: {_show_value(before[key])} -> {_show_value(after[key])}"
            )
    return lines


RESET = "\x1b[0m"
BOLD = "\x1b[1m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
CYAN = "\x1b[36m"
FILE_HEADERS = ("--- ", "+++ ")


def colorize(line: str) -> str:
    """Color one line of a diff the way git does.

    Args:
        line: A line of the body diff or of the config changes, without a newline.

    Returns:
        The line wrapped in ANSI codes: bold for the ``---`` and ``+++`` headers,
        cyan for ``@@`` hunks, green for additions, red for removals and yellow for
        changed config keys. Other lines are returned as they are.
    """
    if line.startswith(FILE_HEADERS):
        return f"{BOLD}{line}{RESET}"
    colors = {"@": CYAN, "+": GREEN, "-": RED, "~": YELLOW}
    color = colors.get(line[:1])
    return f"{color}{line}{RESET}" if color else line


def versions_differ(old: Version, new: Version) -> bool:
    """Tell whether two versions differ in body or config.

    Args:
        old: The version the comparison starts from.
        new: The version it goes to.

    Returns:
        True if the bodies differ or any config key changed. This is what
        ``--exit-code`` turns into the exit status.
    """
    return bool(body_diff(old, new)) or bool(config_changes(old.config, new.config))


NO_DIFFERENCES_TEXT = "No differences."


def render_diff(old: Version, new: Version, color: bool = False) -> str:
    """Draw the output of ``prompt diff``.

    Args:
        old: The version the diff starts from.
        new: The version it goes to.
        color: Whether to color the diff and the config changes.

    Returns:
        Two header lines naming the versions, a blank line, the unified diff of the
        bodies if they differ, and a block of config changes if those differ. The
        text is ``No differences.`` after the headers when nothing differs.
    """
    lines = [
        f"from: {old.id} [{old.type}] {old.message}",
        f"to: {new.id} [{new.type}] {new.message}",
        "",
    ]
    sections = [body_diff(old, new), config_changes(old.config, new.config)]
    shown = [section for section in sections if section]
    if not shown:
        return "\n".join([*lines, NO_DIFFERENCES_TEXT])
    paint = colorize if color else str
    for index, section in enumerate(shown):
        if index:
            lines.append("")
        lines.extend(paint(line) for line in section)
    return "\n".join(lines)
