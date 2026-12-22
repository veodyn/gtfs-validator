"""The trip fingerprint `StopTimeTravelSpeedValidator` groups by.

Upstream does not scan every trip. It first collapses trips that would produce identical
findings, keyed by a 64-bit fingerprint of the route id and the stop pattern: stop ids with
arrival and departure times. One trip of each group is analysed and every trip in the group
gets the notices. Two trips of the same route calling at the same stops at the same times are
therefore one unit of work, which is what keeps a feed of a thousand identical weekday trips
from being a thousand scans.

Grouping by the tuple would collapse the same trips. The fingerprint is here because its
*value* is also the multimap key, so it decides the order the groups, and therefore the
notices, come out in. See `gtfs_validator.farmhash`.

Two details of the byte stream are Java's rather than Python's, and both change the hash:

- `String.length()` counts UTF-16 code units, so an id holding an emoji is longer than its
  character count. Measured against Guava: using the character count disagreed on every trip
  whose route or stop id held a non-BMP character.
- An unset time is not skipped. `GtfsTime.getSecondsSinceMidnight()` on the type default is
  0, and the fingerprint takes it, so a stop time with no times still contributes eight bytes.
"""

from __future__ import annotations

import struct
from array import array
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from gtfs_validator.farmhash import fingerprint64
from gtfs_validator.javahash import long_multimap_order, multimap_order
from gtfs_validator.javatext import utf16_length
from gtfs_validator.rules._shared import stop_coordinates, stop_time_trips
from gtfs_validator.rules._shared.render import hhmmss
from gtfs_validator.rules._shared.travel_speed_screen import (
    SECONDS_PER_HOUR,
    SpeedScreen,
    distance_km,
    time_between,
)

ARRIVAL = "arrival_time"
DEPARTURE = "departure_time"
STOP_ID = "stop_id"
SEQUENCE = "stop_sequence"
TRIPS = "trips.txt"
ROUTES = "routes.txt"

_INT = struct.Struct("<i")
_TWO_TIMES = struct.Struct("<ii")
# getMaxVehicleSpeedKph, keyed by the enum's numbers. The comments are upstream's reasons.
MAX_SPEED_KPH = {
    0: 100.0,  # light rail: the Houston METRORail reaches 100
    1: 150.0,  # subway
    2: 500.0,  # rail: a maglev bullet train reaches 500
    3: 150.0,  # bus
    4: 80.0,  # ferry
    5: 30.0,  # cable tram: a cable car averages 15, with a safety gap
    6: 50.0,  # aerial lift: a fast aerial tramway runs at 43, with a safety gap
    7: 50.0,  # funicular
    11: 150.0,  # trolleybus
    12: 150.0,  # monorail
}
# The `default:` arm. Reachable: a route_type outside the enum draws a warning rather than an
# error, so the row is kept and its getter returns the unrecognised constant. Measured on a
# route of type 99, whose trip is reported at 222.39 km/h.
DEFAULT_MAX_SPEED_KPH = 200.0

_CACHE_KEY = "travel_speed_groups"


@dataclass(frozen=True)
class Group:
    """Trips upstream considers interchangeable, and the threshold their route sets.

    `trips` holds the trips.txt rows in the order the trip-id multimap yields them, and the
    first of them is the one upstream analyses. Which rows a notice *names* differs between the
    two codes and is each rule's business, not this one's.

    **No stop times here, and no hop distances either.** Both are per trip, and a feed where
    every trip has its own stop pattern is a feed with one group per trip, so keeping either
    would hold the whole of `stop_times.txt` by a longer route. `scan_rows` fetches the first
    trip's rows and measures its hops when a rule is ready to walk them.
    """

    trips: list[dict]
    max_speed_kph: float


def analysis(feed) -> tuple[dict[str, dict], list[Group]]:
    """The stops index and the groups either rule could report, built once per feed for both.

    Both codes come from one upstream validator that groups the feed's trips once and runs
    both scans over each group. Two rules doing that separately would fingerprint every trip
    twice, so the result is memoised the way the other shared helpers do it.
    """
    cached = feed.cache.get(_CACHE_KEY)
    if cached is None:
        cached = _build(feed)
        feed.cache[_CACHE_KEY] = cached
    return cached


def _build(feed) -> tuple[dict[str, dict], list[Group]]:
    stops = stop_coordinates.stops_by_id(feed)
    route_of_trip = _routes_by_trip(feed)
    routes = _first_by_id(feed, ROUTES, "route_id")

    ordered_ids = multimap_order(stop_time_trips.trip_ids(feed))
    rank = {trip_id: index for index, trip_id in enumerate(ordered_ids)}
    screen = SpeedScreen(stops)
    may_report: set[int] = set()
    first_rank: dict[int, int] = {}
    ranks, fingerprints = array("q"), array("q")
    for trip_id, stop_times in stop_time_trips.stream_values(feed, (STOP_ID, ARRIVAL, DEPARTURE)):
        if trip_id not in route_of_trip:
            continue
        route_id = route_of_trip[trip_id] or ""
        fingerprint = trip_fingerprint(route_id, stop_times)
        position = rank[trip_id]
        ranks.append(position)
        fingerprints.append(fingerprint)
        earliest = first_rank.get(fingerprint)
        if earliest is None or position < earliest:
            first_rank[fingerprint] = position
        route = routes.get(route_id)
        if route is None or fingerprint in may_report:
            continue
        stop_ids, arrivals, departures = zip(*stop_times, strict=True)
        unset_or_midnight = not (all(arrivals) and all(departures))
        if earliest is not None and not unset_or_midnight:
            continue
        if screen.may_report(
            [stop_id or "" for stop_id in stop_ids],
            arrivals,
            departures,
            max_speed_kph(route.get("route_type")),
        ):
            may_report.add(fingerprint)

    members: dict[int, list[int]] = {fingerprint: [] for fingerprint in may_report}
    for position, fingerprint in zip(ranks, fingerprints, strict=True):
        if fingerprint in members:
            members[fingerprint].append(position)
    if not members:
        return stops, []

    groups = []
    for fingerprint in long_multimap_order(sorted(first_rank, key=first_rank.__getitem__)):
        if fingerprint not in members:
            continue
        trips = _first_trips(feed, [ordered_ids[at] for at in sorted(members[fingerprint])])
        route = routes[trips[0].get("route_id") or ""]
        groups.append(Group(trips=trips, max_speed_kph=max_speed_kph(route.get("route_type"))))
    return stops, groups


def _routes_by_trip(feed) -> dict[str, str | None]:
    routes: dict[str, str | None] = {}
    for row in feed.rows(TRIPS):
        trip_id = row.get("trip_id")
        if trip_id is not None:
            routes.setdefault(trip_id, row.get("route_id"))
    return routes


def _first_trips(feed, trip_ids: list[str]) -> list[dict]:
    trips = []
    for start in range(0, len(trip_ids), stop_time_trips.BATCH_TRIPS):
        batch = trip_ids[start : start + stop_time_trips.BATCH_TRIPS]
        found = feed.rows_for_keys(TRIPS, "trip_id", batch)
        trips += [found[trip_id][0] for trip_id in batch]
    return trips


def scan_rows(feed, stops: dict[str, dict], group: Group) -> tuple[list[dict], list[float]]:
    """The stop times upstream analyses for a group, and the hop distances over them.

    The first member's rows: upstream scans one trip per group and gives the findings to every
    member. Fetched per group rather than held on the Group, and measured here rather than
    stored, because both are the size of the group's trips and there can be a group per trip.
    """
    rows = rows_for_trip(feed, group.trips[0])
    return rows, hop_distances(stops, rows)


def rows_for_trip(feed, trip: dict) -> list[dict]:
    """One trips.txt row's stop times, in stop_sequence order."""
    return stop_time_trips.rows_for_trip(feed, trip["trip_id"])


def _first_by_id(feed, filename: str, column: str) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for row in feed.rows(filename):
        key = row.get(column)
        if key is not None:
            index.setdefault(key, row)
    return index


def max_speed_kph(route_type) -> float:
    return MAX_SPEED_KPH.get(route_type, DEFAULT_MAX_SPEED_KPH)


def coordinates(stops: dict[str, dict], row: dict) -> tuple[float, float] | None:
    """The stop time's coordinates, or None when the stop resolves to nothing.

    An unset stop_id reads as `""` through the getter, which is a lookup that finds nothing
    rather than a reason to skip the row earlier.
    """
    return stop_coordinates.optional_coordinates_of(stops, row.get(STOP_ID) or "")


def hop_distances(stops: dict[str, dict], rows: list[dict]) -> list[float]:
    """`findDistancesKmBetweenStops`, including the two asymmetries it carries.

    The first stop goes through the *non*-optional lookup, so a trip whose first stop resolves
    to nothing measures its first hop from latitude 0, longitude 0 rather than skipping it.
    Every later stop goes through the optional one, and an unresolvable one contributes a
    distance of 0 **without** becoming the point the next hop is measured from.
    """
    distances = []
    current = stop_coordinates.coordinates_of(stops, rows[0].get(STOP_ID) or "")
    for index in range(len(rows) - 1):
        following = coordinates(stops, rows[index + 1])
        if following is None:
            distances.append(0.0)
            continue
        distances.append(distance_km(current, following))
        current = following
    return distances


def speed_kph(distance: float, start: dict, end: dict) -> float:
    """`getSpeedKphBetweenStops`: the distance over the time from one departure to the next
    arrival, which excludes however long the vehicle stands at the first stop."""
    return (
        distance * SECONDS_PER_HOUR / time_between(seconds(end, ARRIVAL), seconds(start, DEPARTURE))
    )


def seconds(row: dict, column: str) -> int:
    """The seconds a `GtfsTime` getter returns, which is 0 when the field is unset."""
    return row.get(column) or 0


def trip_fingerprint(route_id: str, stop_times: Sequence[tuple]) -> int:
    """`TripAndStopTimes.tripFprint()`, in the order Guava's `Hasher` was fed."""
    parts = [_counted_chars(route_id), _INT.pack(len(stop_times))]
    for stop_id, arrival, departure in stop_times:
        parts.append(_counted_chars(stop_id or ""))
        parts.append(_TWO_TIMES.pack(arrival or 0, departure or 0))
    return fingerprint64(b"".join(parts))


@lru_cache(maxsize=1 << 16)
def _counted_chars(value: str) -> bytes:
    return _INT.pack(utf16_length(value)) + value.encode("utf-16-le")


def pair_context(
    trip: dict,
    start: dict,
    start_stop: dict,
    end: dict,
    end_stop: dict,
    speed: float,
    distance: float,
) -> dict:
    """The context both notices carry, in the field order Gson wrote them in.

    The two notice classes declare the same fifteen fields, so this is one function rather
    than two identical ones. Which rows the callers pass is where they differ.
    """
    return {
        "tripCsvRowNumber": trip["_row_number"],
        "tripId": trip.get("trip_id") or "",
        "routeId": trip.get("route_id") or "",
        "speedKph": speed,
        "distanceKm": distance,
        "csvRowNumber1": start["_row_number"],
        "stopSequence1": start.get(SEQUENCE) or 0,
        "stopId1": start.get(STOP_ID) or "",
        "stopName1": start_stop.get("stop_name") or "",
        "departureTime1": hhmmss(seconds(start, DEPARTURE)),
        "csvRowNumber2": end["_row_number"],
        "stopSequence2": end.get(SEQUENCE) or 0,
        "stopId2": end.get(STOP_ID) or "",
        "stopName2": end_stop.get("stop_name") or "",
        "arrivalTime2": hhmmss(seconds(end, ARRIVAL)),
    }
