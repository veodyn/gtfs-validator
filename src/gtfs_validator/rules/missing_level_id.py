"""MissingLevelIdValidator: an elevator endpoint that does not say which floor.

Only endpoints of a pathway whose mode is ELEVATOR, and only those whose stop
carries no level_id. Measured: an elevator between a platform with a level and one
without reports the one without, while a walkway endpoint with no level is untouched.

A named endpoint that is not in stops.txt is skipped; the broken reference is another
rule's to report.
"""

from __future__ import annotations

from collections.abc import Container, Iterator

from gtfs_validator.context import Context
from gtfs_validator.javahash import hashmap_order
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules.registry import file_rule

# GtfsPathwayMode.ELEVATOR.
ELEVATOR = 5
ENDS = ("from_stop_id", "to_stop_id")


@file_rule(code="missing_level_id", severity=Severity.ERROR)
def check(feed, ctx: Context) -> Iterator[Notice]:
    endpoints = dict.fromkeys(
        pathway.get(end) or ""
        for pathway in feed.rows("pathways.txt")
        if pathway.get("pathway_mode") == ELEVATOR
        for end in ENDS
    )
    if not endpoints:
        return
    first_stops = _first_stop_by_id(feed, endpoints)
    for stop_id in hashmap_order(endpoints):
        stop = first_stops.get(stop_id)
        if stop is None or stop.get("level_id") is not None:
            continue
        yield Notice(
            "missing_level_id",
            Severity.ERROR,
            {
                "csvRowNumber": stop["_row_number"],
                "stopId": stop_id,
                # The generated entity returns the String default, so a blank name
                # reports "" rather than dropping the key; see unused_station.
                "stopName": stop.get("stop_name") or "",
            },
        )


def _first_stop_by_id(feed, wanted: Container[str]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for stop in feed.rows("stops.txt"):
        stop_id = stop.get("stop_id")
        if stop_id in wanted:
            found.setdefault(stop_id, stop)
    return found
