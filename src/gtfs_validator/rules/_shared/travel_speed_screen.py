from __future__ import annotations

from collections.abc import Sequence
from itertools import accumulate, pairwise
from math import inf

from gtfs_validator.rules._shared import stop_coordinates
from gtfs_validator.s2earth import distance_meters

SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600
FAR_THRESHOLD_KM = 10.0
REMEMBERED_HOPS = 1 << 18


def time_between(arrival: int, departure: int) -> int:
    """`getTimeBetweenStops`, whose two adjustments are both upstream's.

    Time that does not advance becomes a minute, which avoids dividing by zero and reporting a
    negative speed. Times that both land on a whole minute get a minute added, because a
    scheduling system writing minute resolution leaves up to 30 seconds of error either side.
    """
    elapsed = arrival - departure
    if elapsed <= 0:
        return SECONDS_PER_MINUTE
    if arrival % SECONDS_PER_MINUTE == 0 and departure % SECONDS_PER_MINUTE == 0:
        elapsed += SECONDS_PER_MINUTE
    return elapsed


def distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """`S2Earth.getDistanceKm`, which is the metre distance divided by 1000."""
    return distance_meters(first[0], first[1], second[0], second[1]) / 1000.0


class SpeedScreen:
    def __init__(self, stops: dict[str, dict]) -> None:
        self._located = {
            stop_id: point
            for stop_id in stops
            if (point := stop_coordinates.optional_coordinates_of(stops, stop_id)) is not None
        }
        self._hops: dict[tuple[str, str], float] = {}

    def may_report(
        self,
        stop_ids: Sequence[str],
        arrivals: Sequence[int | None],
        departures: Sequence[int | None],
        max_speed_kph: float,
    ) -> bool:
        if not all(stop_id in self._located for stop_id in stop_ids):
            return True
        hops = [self._hop(pair) for pair in pairwise(stop_ids)]
        return self._neighbours_too_fast(
            stop_ids, arrivals, departures, hops, max_speed_kph
        ) or _span_may_be_too_fast(arrivals, departures, hops, max_speed_kph)

    def _hop(self, pair: tuple[str, str]) -> float:
        distance = self._hops.get(pair)
        if distance is None:
            if len(self._hops) >= REMEMBERED_HOPS:
                self._hops.clear()
            distance = distance_km(self._located[pair[0]], self._located[pair[1]])
            self._hops[pair] = distance
        return distance

    def _neighbours_too_fast(self, stop_ids, arrivals, departures, hops, max_speed_kph) -> bool:
        start = 0
        departure = departures[0]
        if departure is None:
            return False
        for end in range(1, len(stop_ids)):
            arrival = arrivals[end]
            if arrival is None:
                continue
            adjacent = start == end - 1
            distance = hops[start] if adjacent else self._hop((stop_ids[start], stop_ids[end]))
            if distance * SECONDS_PER_HOUR / time_between(arrival, departure) > max_speed_kph:
                return True
            start = end
            departure = departures[end]
            if departure is None:
                return False
        return False


def _span_may_be_too_fast(arrivals, departures, hops, max_speed_kph) -> bool:
    travelled = [0.0, *accumulate(hops)]
    rounding_km = 1e-6 + travelled[-1] * 1e-9
    far_km = FAR_THRESHOLD_KM - rounding_km
    if travelled[-1] <= far_km:
        return False
    km_per_second = max_speed_kph / SECONDS_PER_HOUR
    minute_km = km_per_second * SECONDS_PER_MINUTE
    earliest = earliest_on_the_minute = inf
    far_enough = 0
    for end, arrival in enumerate(arrivals):
        if arrival is None:
            continue
        reached = travelled[end]
        while reached - travelled[far_enough] > far_km:
            departure = departures[far_enough]
            if departure is not None:
                margin = travelled[far_enough] - km_per_second * departure
                if departure % SECONDS_PER_MINUTE:
                    earliest = min(earliest, margin)
                else:
                    earliest_on_the_minute = min(earliest_on_the_minute, margin)
            far_enough += 1
        margin = reached - km_per_second * arrival + rounding_km
        padding = 0.0 if arrival % SECONDS_PER_MINUTE else minute_km
        if margin > earliest or margin - padding > earliest_on_the_minute:
            return True
    return False
