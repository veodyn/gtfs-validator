from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.rules._shared.lat_lon import near_origin_or_pole
from gtfs_validator.rules._shared.location_types import STATION, STOP, location_type_of
from gtfs_validator.rules._shared.stop_coordinates import stops_by_id
from gtfs_validator.s2earth import distance_meters

STOPS = "stops.txt"
FAR_THRESHOLD_METERS = 1_000.0
TOO_FAR_THRESHOLD_METERS = 10_000.0


def distant_children(feed) -> Iterator[dict]:
    stops = stops_by_id(feed)
    for child in feed.rows(STOPS):
        parent_id = child.get("parent_station")
        if location_type_of(child) != STOP or parent_id is None or not _usable(child):
            continue
        parent = stops.get(parent_id)
        if parent is None or location_type_of(parent) != STATION or not _usable(parent):
            continue
        distance = distance_meters(
            child["stop_lat"], child["stop_lon"], parent["stop_lat"], parent["stop_lon"]
        )
        if distance > FAR_THRESHOLD_METERS:
            yield {
                "childStopId": child.get("stop_id"),
                "childStopLat": child["stop_lat"],
                "childStopLon": child["stop_lon"],
                "parentStationId": parent.get("stop_id"),
                "parentStationLat": parent["stop_lat"],
                "parentStationLon": parent["stop_lon"],
                "distance": distance,
            }


def _usable(stop: dict) -> bool:
    latitude, longitude = stop.get("stop_lat"), stop.get("stop_lon")
    if latitude is None or longitude is None:
        return False
    return not near_origin_or_pole(latitude, longitude)
