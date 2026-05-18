"""Turning loaded prompts into the text and JSON the read commands print."""

from datetime import UTC, datetime, tzinfo

from promptverse.ids import parse_id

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
