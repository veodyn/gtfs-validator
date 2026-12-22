"""StopTimesShapeDistTraveledPresenceValidator: a distance on a zone, not a stop.

A `shape_dist_traveled` measures progress along a shape, which a location group or
GeoJSON location has no position on, so carrying one is an error. Only rows with **no**
`stop_id` are considered: a real stop may carry a distance freely.

Measured: on a trip whose second stop time names a location group and a distance, the
jar reports that row with `locationId` as `""` rather than dropping the key, and says
nothing about a normal stop carrying a distance or a location group without one.
"""

from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules.registry import rule

CODE = "forbidden_shape_dist_traveled"
ZONE_COLUMNS = ("location_id", "location_group_id")


@rule(
    code=CODE,
    severity=Severity.ERROR,
    filename="stop_times.txt",
    requires_any_column=ZONE_COLUMNS,
)
def check(row: dict, ctx: Context) -> Iterator[Notice]:
    if row.get("stop_id") is not None:
        return
    if row.get("location_group_id") is None and row.get("location_id") is None:
        return
    distance = row.get("shape_dist_traveled")
    if distance is None:
        return
    yield Notice(
        CODE,
        Severity.ERROR,
        {
            "csvRowNumber": row["_row_number"],
            "tripId": row.get("trip_id"),
            "locationGroupId": row.get("location_group_id") or "",
            "locationId": row.get("location_id") or "",
            "shapeDistTraveled": distance,
        },
    )
