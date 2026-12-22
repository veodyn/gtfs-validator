from __future__ import annotations

import random

import pytest

from fasttravel import CONSECUTIVE, CTX, FAR, T0800, feed, route, stop, stop_time, trip
from gtfs_validator.rules import registry
from gtfs_validator.rules._shared import travel_speed, travel_speed_screen
from gtfs_validator.rules._shared.travel_speed_screen import SpeedScreen

ROUTE_TYPES = [2, 3, 4, 5, 99, None]
STOPS_ALONG_THE_LINE = 60


def random_time(rng, clock, sparse):
    roll = rng.random()
    if roll < sparse:
        return None
    if roll < sparse + 0.02:
        return 0
    return clock


def random_tables(seed):
    rng = random.Random(seed)  # noqa: S311
    step = rng.choice([0.002, 0.011, 0.05])
    stop_rows = [
        stop(f"P{index}", index + 2, 40.0 + index * step) for index in range(STOPS_ALONG_THE_LINE)
    ]
    stop_rows.append(stop("CHILD", 90, parent="P3"))
    stop_rows.append(stop("NOWHERE", 91))
    names = [row["stop_id"] for row in stop_rows[:-1]]
    odd_names = ["CHILD", "NOWHERE", "UNDECLARED", None] if rng.random() < 0.3 else names
    sparse = rng.choice([0, 0, 0.1, 0.6])
    resolution = rng.choice([1, 30, 60])
    pace = rng.choice([0.3, 1.0, 1.5])
    times, trips = [], []
    for number in range(rng.randint(1, 8)):
        trip_id = f"T{number}"
        trips.append(trip(trip_id, number + 2, f"R{rng.randrange(len(ROUTE_TYPES) + 1)}"))
        if number and rng.random() < 0.4:
            copied = [row for row in times if row["trip_id"] == f"T{number - 1}"]
            trips[-1]["route_id"] = trips[-2]["route_id"]
            for row in copied:
                twin = {**row, "trip_id": trip_id, "_row_number": len(times) + 2}
                for column in ("arrival_time", "departure_time"):
                    if not twin[column]:
                        twin[column] = rng.choice([None, 0])
                times.append(twin)
            continue
        clock, position = T0800 + rng.randrange(100), rng.randrange(10)
        for sequence in range(rng.randint(1, 25)):
            name = rng.choice(odd_names) if rng.random() < 0.1 else names[position]
            arrival = clock // resolution * resolution
            clock += rng.choice([0, 0, 30, 60])
            departure = clock // resolution * resolution
            times.append(stop_time(len(times) + 2, trip_id, sequence, name, 0))
            times[-1]["arrival_time"] = random_time(rng, arrival, sparse)
            times[-1]["departure_time"] = random_time(rng, departure, sparse)
            stride = rng.randrange(4)
            position = (position + stride) % STOPS_ALONG_THE_LINE
            clock += int(stride * step * 111.2 / 150 * 3600 * pace) + rng.choice([-60, 0, 0, 45])
            clock = max(clock, 0)
    routes = [route(f"R{index}", index + 2, kind) for index, kind in enumerate(ROUTE_TYPES)]
    return {"stop_times": times, "trips": trips, "routes": routes, "stop_rows": stop_rows}


def reported(tables):
    registry.load_rules()
    view = feed(**tables)
    return {
        code: [notice.context for notice in registry.FILE_REGISTRY[code].func(view, CTX)]
        for code in (CONSECUTIVE, FAR)
    }


def reported_without_the_screen(tables, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(SpeedScreen, "may_report", lambda *_: True)
        return reported(tables)


def test_the_screen_hides_no_notice(monkeypatch):
    seen = {CONSECUTIVE: 0, FAR: 0}
    far_alone = silent = 0
    for seed in range(400):
        tables = random_tables(seed)
        expected = reported_without_the_screen(tables, monkeypatch)
        assert reported(tables) == expected, seed
        for code in seen:
            seen[code] += bool(expected[code])
        far_alone += bool(expected[FAR]) and not expected[CONSECUTIVE]
        silent += not any(expected.values())
    assert min(seen[CONSECUTIVE], seen[FAR], far_alone, silent) > 15


def line(count, gap_seconds, first=T0800):
    stop_rows = [stop(f"P{index}", index + 2, 40.0 + index * 0.011) for index in range(count)]
    times = [
        stop_time(index + 2, "T1", index, f"P{index}", first + index * gap_seconds)
        for index in range(count)
    ]
    return {"stop_times": times, "stop_rows": stop_rows}


@pytest.mark.parametrize(("gap_seconds", "groups"), [(60, 0), (0, 1)])
def test_only_groups_that_could_be_reported_are_kept(gap_seconds, groups):
    assert len(travel_speed.analysis(feed(**line(11, gap_seconds)))[1]) == groups


@pytest.mark.parametrize("silent_first", [True, False])
def test_a_midnight_time_and_an_unset_one_are_judged_apart_inside_one_group(
    monkeypatch, silent_first
):
    stop_rows = [stop("A", 2, 40.0), stop("B", 3, 41.0)]
    midnight, unset = ("T2", "T1") if silent_first else ("T1", "T2")
    times = [
        stop_time(2, midnight, 1, "A", 0),
        stop_time(3, midnight, 2, "B", 0),
        stop_time(4, unset, 1, "A", 0),
        {**stop_time(5, unset, 2, "B", 0), "arrival_time": None},
    ]
    tables = {"stop_times": times, "trips": [trip("T1", 2), trip("T2", 3)], "stop_rows": stop_rows}
    assert reported(tables) == reported_without_the_screen(tables, monkeypatch)


def test_remembered_hops_stay_bounded(monkeypatch):
    monkeypatch.setattr(travel_speed_screen, "REMEMBERED_HOPS", 4)
    stops = {f"P{index}": stop(f"P{index}", index, 40.0 + index) for index in range(20)}
    screen = SpeedScreen(stops)
    clock = [T0800 + index * 36_000 for index in range(20)]
    assert screen.may_report(list(stops), clock, clock, 150.0) is False
    assert len(screen._hops) <= 4


@pytest.mark.parametrize(
    ("start_second", "seconds_taken", "reports"), [(1, 239, 1), (0, 241, 1), (0, 240, 0)]
)
def test_only_two_whole_minute_times_get_the_extra_minute(start_second, seconds_taken, reports):
    tables = line(10, 0, first=T0800 + start_second)
    tables["stop_times"][-1]["arrival_time"] += seconds_taken
    assert len(reported(tables)[FAR]) == reports
    assert len(travel_speed.analysis(feed(**tables))[1]) == reports
