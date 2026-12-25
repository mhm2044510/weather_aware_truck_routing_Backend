"""Text of trip.routenote: why a trip has fewer routes than the maximum.

Example: "SLOW:3;SIMILAR:2". The codes are those of the Engine's alternatives module,
each with the number of routes that were rejected for it.
"""

from ..Data.Responses.routes_response import RouteRejection

MAX_LENGTH = 50  # trip.routenote is a varchar(50)


def write_route_note(rejections):
    """Return the note for {reason: count}, or None when there is nothing to say."""
    note = ""
    # The most frequent reason first. A reason that no longer fits is left out.
    for reason, count in sorted(rejections.items(), key=lambda item: -item[1]):
        part = f"{';' if note else ''}{reason}:{count}"
        if len(note + part) <= MAX_LENGTH:
            note += part
    return note or None


def read_route_note(note):
    """Return the reasons of a saved note. Skips anything that is not a reason, so a
    note written by hand never breaks the trip."""
    rejections = []
    for part in (note or "").split(";"):
        reason, separator, count = part.partition(":")
        if reason and separator and count.isdecimal():
            rejections.append(RouteRejection(reason=reason, count=int(count)))
    return rejections
