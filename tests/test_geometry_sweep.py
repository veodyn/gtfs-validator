from __future__ import annotations

import random

import pytest

from gtfs_validator.geometry import validity
from gtfs_validator.geometry.predicates import segments_of, segments_touch_or_overlap
from gtfs_validator.geometry.sweep import cross_pairs, self_pairs


def seeded(seed):
    return random.Random(seed)  # noqa: S311


def random_ring(rng, count, span):
    points = [(float(rng.randint(0, span)), float(rng.randint(0, span))) for _ in range(count)]
    return [*points, points[0]]


def boxes_meet(first, second):
    (a, b), (c, d) = first, second
    return (
        min(a[0], b[0]) <= max(c[0], d[0])
        and min(c[0], d[0]) <= max(a[0], b[0])
        and min(a[1], b[1]) <= max(c[1], d[1])
        and min(c[1], d[1]) <= max(a[1], b[1])
    )


def staircase(steps):
    lower = [(float(step), float(step)) for step in range(steps)]
    upper = [(float(step), float(step) + 0.5) for step in reversed(range(steps))]
    return [*lower, *upper, lower[0]]


@pytest.mark.parametrize("seed", range(6))
def test_self_pairs_are_exactly_the_index_pairs_whose_boxes_meet(seed):
    rng = seeded(seed)
    segments = segments_of(random_ring(rng, 300, 40))
    expected = {
        (first, second)
        for first in range(len(segments))
        for second in range(first + 1, len(segments))
        if boxes_meet(segments[first], segments[second])
    }
    found = list(self_pairs(segments))
    assert len(found) == len(set(found))
    assert set(found) == expected


@pytest.mark.parametrize("seed", range(6))
def test_cross_pairs_are_exactly_the_segment_pairs_whose_boxes_meet(seed):
    rng = seeded(seed)
    first = segments_of(random_ring(rng, 150, 30))
    second = segments_of(random_ring(rng, 120, 30))
    expected = sorted(
        (left, right) for left in first for right in second if boxes_meet(left, right)
    )
    assert sorted(cross_pairs(first, second)) == expected


@pytest.mark.parametrize("seed", range(4))
def test_no_pair_sharing_a_point_is_filtered_out(seed):
    rng = seeded(seed)
    segments = segments_of(random_ring(rng, 80, 6))
    kept = set(self_pairs(segments))
    touching = {
        (first, second)
        for first in range(len(segments))
        for second in range(first + 1, len(segments))
        if segments_touch_or_overlap(segments[first], segments[second])
    }
    assert touching
    assert touching <= kept


def test_a_ring_of_disjoint_edges_is_never_tested_pair_by_pair(monkeypatch):
    ring = staircase(1000)
    segment_count = len(ring) - 1
    tested = []
    original = validity.segments_cross

    def counting(first, second):
        tested.append((first, second))
        return original(first, second)

    monkeypatch.setattr(validity, "segments_cross", counting)
    assert validity.validate_polygon([ring]) is None
    assert 0 < len(tested) < 3 * segment_count
    assert segment_count * (segment_count - 1) // 2 > 1000 * len(tested)


def test_rings_far_apart_skip_every_exact_comparison(monkeypatch):
    shell = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0), (0.0, 0.0)]
    holes = [
        [(x, 10.0), (x + 1.0, 10.0), (x + 1.0, 11.0), (x, 11.0), (x, 10.0)]
        for x in (10.0, 30.0, 50.0, 70.0)
    ]
    tested = []
    original = validity.segments_touch_or_overlap

    def counting(first, second):
        tested.append((first, second))
        return original(first, second)

    monkeypatch.setattr(validity, "segments_touch_or_overlap", counting)
    assert validity._touch_points(holes[0], holes[1]) == set()
    assert validity._touch_points(shell, holes[0]) == set()
    assert tested == []
    assert not validity._members_intersect([holes[0]], [holes[2]])
