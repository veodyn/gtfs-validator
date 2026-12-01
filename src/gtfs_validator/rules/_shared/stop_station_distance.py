from __future__ import annotations

import math
from collections.abc import Iterator
from typing import NamedTuple

from gtfs_validator.rules._shared.lat_lon import near_origin_or_pole
from gtfs_validator.rules._shared.location_types import STATION, STOP, location_type_of
from gtfs_validator.s2earth import RADIUS_METERS, distance_meters
from gtfs_validator.s2point import to_point

STOPS = "stops.txt"
LEVELS = "levels.txt"
STOPS_TOO_CLOSE = "stops_too_close"
STATIONS_TOO_CLOSE = "stations_too_close"
STOP_TOO_CLOSE_TO_NON_PARENT_STATION = "stop_too_close_to_non_parent_station"
DISTANCE_THRESHOLD_METERS = 2.0
QUERY_BUFFER_METERS = 2.1
CELL_SIZE_UNIT_SPHERE = QUERY_BUFFER_METERS / RADIUS_METERS
NEIGHBOUR_OFFSETS = tuple(
    (dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
)

Cell = tuple[int, int, int]


class Location(NamedTuple):
    row_number: int
    stop_id: str
    latitude: float
    longitude: float
    location_type: int
    parent_station: str | None
    level_id: str | None


class ProximityIndex(NamedTuple):
    locations: list[Location]
    members: dict[Cell, list[int]]
    level_indexes: dict[str, float | None]


def close_pair_notices(feed) -> Iterator[tuple[str, dict]]:
    index = _proximity_index(feed)
    for first, second in _close_pairs(index):
        if _separated_by_level(first, second, index.level_indexes):
            continue
        notice = _classify(first, second)
        if notice is not None:
            yield notice


def _proximity_index(feed) -> ProximityIndex:
    level_indexes: dict[str, float | None] = {}
    for level in feed.rows(LEVELS):
        level_id = level.get("level_id")
        if level_id is not None:
            level_indexes.setdefault(level_id, level.get("level_index"))
    locations = [location for row in feed.rows(STOPS) if (location := _location(row)) is not None]
    members: dict[Cell, list[int]] = {}
    for position, location in enumerate(locations):
        members.setdefault(_cell_of(location), []).append(position)
    return ProximityIndex(locations, members, level_indexes)


def _location(row: dict) -> Location | None:
    latitude, longitude = row.get("stop_lat"), row.get("stop_lon")
    if latitude is None or longitude is None or near_origin_or_pole(latitude, longitude):
        return None
    location_type = location_type_of(row)
    if location_type not in (STOP, STATION):
        return None
    return Location(
        row["_row_number"],
        row.get("stop_id"),
        latitude,
        longitude,
        location_type,
        row.get("parent_station"),
        row.get("level_id"),
    )


def _cell_of(location: Location) -> Cell:
    x, y, z = to_point(location.latitude, location.longitude)
    return (
        math.floor(x / CELL_SIZE_UNIT_SPHERE),
        math.floor(y / CELL_SIZE_UNIT_SPHERE),
        math.floor(z / CELL_SIZE_UNIT_SPHERE),
    )


def _close_pairs(index: ProximityIndex) -> Iterator[tuple[Location, Location]]:
    locations, members = index.locations, index.members
    for position, first in enumerate(locations):
        cx, cy, cz = _cell_of(first)
        later = sorted(
            other
            for dx, dy, dz in NEIGHBOUR_OFFSETS
            for other in members.get((cx + dx, cy + dy, cz + dz), ())
            if other > position
        )
        for other in later:
            second = locations[other]
            distance = distance_meters(
                first.latitude, first.longitude, second.latitude, second.longitude
            )
            if distance < DISTANCE_THRESHOLD_METERS:
                yield first, second


def _separated_by_level(
    first: Location, second: Location, level_indexes: dict[str, float | None]
) -> bool:
    if first.level_id is None or second.level_id is None:
        return False
    first_index = level_indexes.get(first.level_id)
    second_index = level_indexes.get(second.level_id)
    if first_index is None or second_index is None:
        return False
    if first.parent_station is not None and first.parent_station == _parent_or_empty(second):
        return first_index != second_index
    return (
        (first_index >= 0 and second_index < 0)
        or (second_index >= 0 and first_index < 0)
        or (first_index <= 0 and second_index > 0)
        or (second_index <= 0 and first_index > 0)
    )


def _parent_or_empty(location: Location) -> str:
    return "" if location.parent_station is None else location.parent_station


def _classify(first: Location, second: Location) -> tuple[str, dict] | None:
    if first.location_type == STATION and second.location_type == STATION:
        return STATIONS_TOO_CLOSE, _pair_context(first, second)
    if first.location_type == STOP and second.location_type == STOP:
        return STOPS_TOO_CLOSE, _pair_context(first, second)
    stop, station = (first, second) if first.location_type == STOP else (second, first)
    if _parent_or_empty(stop) == station.stop_id:
        return None
    return STOP_TOO_CLOSE_TO_NON_PARENT_STATION, {
        "stopCsvRowNumber": stop.row_number,
        "stopId": stop.stop_id,
        "stopLat": stop.latitude,
        "stopLon": stop.longitude,
        "stationCsvRowNumber": station.row_number,
        "stationId": station.stop_id,
        "stationLat": station.latitude,
        "stationLon": station.longitude,
    }


def _pair_context(first: Location, second: Location) -> dict:
    return {
        "csvRowNumber1": first.row_number,
        "stopId1": first.stop_id,
        "stopLat1": first.latitude,
        "stopLon1": first.longitude,
        "csvRowNumber2": second.row_number,
        "stopId2": second.stop_id,
        "stopLat2": second.latitude,
        "stopLon2": second.longitude,
    }
