"""The sequence: events in the order they happened after the reference, and the step between each two.

Sort the channels by Δt (time after the reference, smallest first); event 1
is the reference, event 2 the first channel to change after it, and so on.
Td1 is the time from event 1 to event 2, Td2 from event 2 to event 3 ... --
"AC detect, then uC high 1.2 ms later, then amplifier reset 3 ms after that".

A channel reference is event 1 itself (its Δt is 0).  A cursor is not a
channel: it is event 1 as a point in time, and Td1 is the first channel's Δt.
Equal Δt keep channel order.  Only channels with an edge after the reference
take part; the others are listed apart.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.measure import ChannelResult, Result

FOUND = ("ok", "reference")


@dataclass
class Event:
    index: int | None           # channel number; None: the cursor (event 1 only)
    name: str
    dt: float                   # time after the reference


@dataclass
class Step:
    """Td<k>: from event k to event k+1 in one capture."""
    k: int
    i: int | None               # from (None: the cursor)
    j: int                      # to
    name_i: str
    name_j: str
    td: float


def events(result: Result) -> list[Event]:
    """The reference, then every channel with an edge after it, in the order they happened."""
    ref = result.reference
    if ref is None:
        return []
    found = sorted((c for c in result.channels if c.status in FOUND and c.dt is not None),
                   key=lambda c: (c.dt, c.status != "reference", c.index))
    out = [Event(c.index, c.name, c.dt) for c in found]
    if ref.channel is None:                                  # a cursor: a point in time, not a channel
        out.insert(0, Event(None, ref.name, 0.0))
    return out


def steps(result: Result) -> list[Step]:
    ev = events(result)
    return [Step(k + 1, x.index, y.index, x.name, y.name, y.dt - x.dt) for k, (x, y) in enumerate(zip(ev, ev[1:]))]


def not_in_sequence(result: Result) -> list[ChannelResult]:
    """Channels measured but without an edge after the reference (no edge, outside the window, no data)."""
    return [c for c in result.channels if c.status not in FOUND and c.status != "excluded"]
