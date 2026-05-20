"""Turning loaded prompts into the text and JSON the read commands print."""

from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo

from promptverse.graph import Graph, build_graph, children, heads
from promptverse.ids import parse_id
from promptverse.model import Version
from promptverse.store import PromptState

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


def render_log(
    state: PromptState, zone: tzinfo | None = None, glyphs: Glyphs = UNICODE_GLYPHS
) -> str:
    """Draw the version tree of a prompt.

    Args:
        state: The prompt as read from disk.
        zone: The zone to show times in, or None for UTC.
        glyphs: The characters to draw with.

    Returns:
        A header line, a blank line, then one line per version with its ID, type,
        message and status aligned in columns.
    """
    active = state.active or NO_ACTIVE_TEXT
    header = f"{state.name}   active: {active}"
    graph = build_graph(state.versions.values())
    order = tree_order(graph, glyphs)
    if not order:
        return header
    head_ids = set(heads(graph))
    lefts = []
    for prefix, version_id in order:
        version = state.versions[version_id]
        lefts.append(f"{prefix}{version_id}  [{version.type}] {version.message}")
    width = max(len(left) for left in lefts)
    rows = []
    for left, (_, version_id) in zip(lefts, order, strict=True):
        row = f"{left.ljust(width)}  {_status(state.versions[version_id], zone)}"
        markers = _markers(state, version_id, head_ids, glyphs)
        rows.append(f"{row}  {markers}" if markers else row)
    return "\n".join([header, "", *rows])
