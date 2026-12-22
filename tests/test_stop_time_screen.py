from __future__ import annotations

import datetime
import random

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import (
    missing_trip_edge,
    stop_time_with_arrival_before_previous_departure_time,
    stop_time_with_only_arrival_or_departure_time,
    too_many_consecutive_stop_times_with_same_time,
)
from gtfs_validator.rules._shared.stop_time_screen import TripsToCheck, trips_to_check
from gtfs_validator.rules.runner import DependencyFailed

CTX = Context(date=datetime.date(2026, 7, 25), country_code="US")
RULES = (
    missing_trip_edge,
    stop_time_with_arrival_before_previous_departure_time,
    stop_time_with_only_arrival_or_departure_time,
    too_many_consecutive_stop_times_with_same_time,
)


def every_trip(feed):
    everything = {row["trip_id"] for row in feed.rows("stop_times.txt")}
    return TripsToCheck(everything, everything, everything, everything)


def random_feed(seed):
    rng = random.Random(seed)  # noqa: S311
    rows = []
    for number in range(rng.randint(1, 10)):
        unset = rng.choice([0, 0, 0.05, 0.5])
        standing = rng.choice([0.05, 0.6, 0.95])
        backwards = rng.choice([0, 0, 0.1])
        clock = rng.choice([0, 28_800])
        for sequence in range(rng.randint(1, 14)):
            if rng.random() > standing:
                clock += rng.choice([30, 60, 600])
            if rng.random() < backwards:
                clock = max(clock - 90, 0)
            arrival = clock
            if rng.random() > standing:
                clock += 30
            row = {
                "trip_id": f"T{number}",
                "stop_sequence": None if rng.random() < 0.02 else sequence // rng.choice([1, 1, 2]),
                "arrival_time": None if rng.random() < unset else arrival,
                "departure_time": None if rng.random() < unset else clock,
            }
            if rng.random() < unset:
                row["arrival_time"] = row["departure_time"] = None
            if rng.random() < 0.1:
                row["start_pickup_drop_off_window"] = 28_800
            rows.append(row)
    if rng.random() < 0.5:
        rng.shuffle(rows)
    for row_number, row in enumerate(rows, 2):
        row["_row_number"] = row_number
    return FakeFeed({"stop_times.txt": rows})


def reported(rule, seed):
    return [notice.context for notice in rule.check(random_feed(seed), CTX)]


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.__name__.rsplit(".", 1)[1])
def test_the_screen_hides_no_notice(monkeypatch, rule):
    silent = 0
    for seed in range(400):
        screened = reported(rule, seed)
        with monkeypatch.context() as patch:
            patch.setattr(rule, "trips_to_check", every_trip)
            assert screened == reported(rule, seed), seed
        silent += not screened
    assert 40 < silent < 360


def rows_at(times):
    return [
        {
            "_row_number": number + 2,
            "trip_id": "T1",
            "stop_sequence": number,
            "arrival_time": arrival,
            "departure_time": departure,
        }
        for number, (arrival, departure) in enumerate(times)
    ]


@pytest.mark.parametrize(
    ("times", "flagged"),
    [
        ([(60 * n, 60 * n + 30) for n in range(12)], ()),
        ([(60, 60)] * 5, ()),
        ([(60, 60)] * 6, ("same_time_run",)),
        ([(60, 90), (80, 100)], ("arrival_before_departure",)),
        ([(60, 60), (None, 90), (120, 120)], ("one_time_without_the_other",)),
        ([(60, 60), (120, 120), (None, None)], ("edge_without_a_time",)),
        ([(60, 60), (None, None), (120, 120)], ()),
    ],
)
def test_only_trips_with_something_to_report_are_checked(times, flagged):
    found = trips_to_check(FakeFeed({"stop_times.txt": rows_at(times)}))
    assert {name for name, trips in found._asdict().items() if trips} == set(flagged)


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.__name__.rsplit(".", 1)[1])
def test_a_failed_table_still_skips_the_rule(rule):
    feed = FakeFeed({"stop_times.txt": rows_at([(60, None)])}, frozenset({"stop_times.txt"}))
    with pytest.raises(DependencyFailed):
        list(rule.check(feed, CTX))


def test_rows_without_a_sequence_do_not_break_up_a_run():
    rows = rows_at([(60, 60), *[(90, 90)] * 5, *[(60, 60)] * 5])
    for row in rows[1:6]:
        row["stop_sequence"] = None
    feed = FakeFeed({"stop_times.txt": rows})
    notices = list(too_many_consecutive_stop_times_with_same_time.check(feed, CTX))
    assert [notice.context["entityCount"] for notice in notices] == [6]
