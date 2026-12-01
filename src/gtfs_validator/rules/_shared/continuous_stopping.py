from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

ROUTES = "routes.txt"
TRIPS = "trips.txt"
STOP_TIMES = "stop_times.txt"
PICKUP = "continuous_pickup"
DROP_OFF = "continuous_drop_off"
CONTINUOUS_FIELDS = (PICKUP, DROP_OFF)
CONTINUOUS_VALUES = frozenset({0, 2, 3})


@dataclass
class StopTimeTally:
    rows: int = 0
    pickup_set: int = 0
    drop_off_set: int = 0
    any_continuous: bool = False


def shapeless_continuous_trip_rows(feed) -> Iterator[int]:
    if not _should_run(feed):
        return
    shapeless = [
        (row["_row_number"], row.get("trip_id"), row.get("route_id"))
        for row in feed.rows(TRIPS)
        if row.get("shape_id") is None
    ]
    if not shapeless:
        return
    routes = _route_behaviour(feed)
    tallies = _stop_time_tallies(feed, {trip_id for _, trip_id, _ in shapeless})
    for row_number, trip_id, route_id in shapeless:
        route_pickup, route_drop_off = routes.get(route_id, (False, False))
        tally = tallies.get(trip_id, StopTimeTally())
        if _continuous(tally, route_pickup, route_drop_off):
            yield row_number


def _should_run(feed) -> bool:
    if any(feed.dependency_failed(name) for name in (ROUTES, TRIPS, STOP_TIMES)):
        return False
    return any(
        feed.has_column(table, field)
        for table in (ROUTES, STOP_TIMES)
        for field in CONTINUOUS_FIELDS
    )


def _route_behaviour(feed) -> dict[object, tuple[bool, bool]]:
    behaviour: dict[object, tuple[bool, bool]] = {}
    for row in feed.rows(ROUTES):
        behaviour.setdefault(
            row.get("route_id"),
            (row.get(PICKUP) in CONTINUOUS_VALUES, row.get(DROP_OFF) in CONTINUOUS_VALUES),
        )
    return behaviour


def _stop_time_tallies(feed, trip_ids: set) -> dict[object, StopTimeTally]:
    tallies: dict[object, StopTimeTally] = {}
    if not any(feed.has_column(STOP_TIMES, field) for field in CONTINUOUS_FIELDS):
        return tallies
    for trip_id, count in feed.group_counts(STOP_TIMES, "trip_id"):
        if trip_id in trip_ids:
            tallies[trip_id] = StopTimeTally(rows=count)
    for row in feed.rows_where_any_set(STOP_TIMES, CONTINUOUS_FIELDS):
        tally = tallies.get(row.get("trip_id"))
        if tally is None:
            continue
        pickup, drop_off = row.get(PICKUP), row.get(DROP_OFF)
        tally.pickup_set += pickup is not None
        tally.drop_off_set += drop_off is not None
        if pickup in CONTINUOUS_VALUES or drop_off in CONTINUOUS_VALUES:
            tally.any_continuous = True
    return tallies


def _continuous(tally: StopTimeTally, route_pickup: bool, route_drop_off: bool) -> bool:
    if tally.rows == 0:
        return route_pickup or route_drop_off
    pickup_falls_back = tally.pickup_set < tally.rows
    drop_off_falls_back = tally.drop_off_set < tally.rows
    return (
        tally.any_continuous
        or (pickup_falls_back and route_pickup)
        or (drop_off_falls_back and route_drop_off)
    )
