"""What the two TransfersInSeatTransferTypeValidator checks share.

An in-seat transfer names trips rather than only stops. Type 4 says the passenger stays in the
vehicle; type 5 says they may not, and upstream validates both identically, because either way the
row is a statement about a specific pair of trips meeting at a specific stop. Both of its checks need the same three things: the
transfer's per-direction fields, the stop it names, and the trip's first and last stop.

"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from gtfs_validator.rules._shared.stop_time_trips import stream_in_order

FILENAME = "transfers.txt"
STOPS = "stops.txt"
STOP_TIMES = "stop_times.txt"

# GtfsTransferType.IN_SEAT_TRANSFER_ALLOWED and IN_SEAT_TRANSFER_NOT_ALLOWED.
IN_SEAT_TYPES = (4, 5)


@dataclass(frozen=True)
class Direction:
    """One end of a transfer, and the field names its notices report."""

    stop_field: str
    trip_field: str
    #: Whether the transfer stop should be the trip's last stop rather than its first.
    wants_last: bool
    #: Upstream's TransferDirection carries the route field too, which the trip-reference
    #: codes report. It lives here rather than in a second record because it is one concept.
    route_field: str


DIRECTIONS = (
    Direction("from_stop_id", "from_trip_id", wants_last=True, route_field="from_route_id"),
    Direction("to_stop_id", "to_trip_id", wants_last=False, route_field="to_route_id"),
)


def in_seat_transfers(feed) -> list[dict]:
    return [row for row in feed.rows(FILENAME) if row.get("transfer_type") in IN_SEAT_TYPES]


class TripEnds(NamedTuple):
    first_stop_id: str
    last_stop_id: str
    visited_named_stop_ids: set[str]


def trip_ends(feed, named_stops_by_trip: dict[str, set[str]]) -> dict[str, TripEnds]:
    ends: dict[str, TripEnds] = {}
    for trip_id, rows in stream_in_order(feed, named_stops_by_trip):
        if not rows:
            continue
        stop_ids = [row.get("stop_id") or "" for row in rows]
        visited = named_stops_by_trip[trip_id].intersection(stop_ids)
        ends[trip_id] = TripEnds(stop_ids[0], stop_ids[-1], visited)
    return ends
