from __future__ import annotations

from collections.abc import Iterator, Sequence

from gtfs_validator.geometry.predicates import Segment

Box = tuple[float, float, float, float]


def _box(segment: Segment) -> Box:
    (x1, y1), (x2, y2) = segment
    return (min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2))


def _y_overlap(first: Box, second: Box) -> bool:
    return first[2] <= second[3] and second[2] <= first[3]


def self_pairs(segments: Sequence[Segment]) -> Iterator[tuple[int, int]]:
    boxes = [_box(segment) for segment in segments]
    order = sorted(range(len(boxes)), key=lambda index: boxes[index][0])
    count = len(order)
    for position in range(count):
        index = order[position]
        box = boxes[index]
        following = position + 1
        while following < count:
            other = order[following]
            candidate = boxes[other]
            if candidate[0] > box[1]:
                break
            if _y_overlap(box, candidate):
                yield (index, other) if index < other else (other, index)
            following += 1


def cross_pairs(
    first: Sequence[Segment], second: Sequence[Segment]
) -> Iterator[tuple[Segment, Segment]]:
    tagged = [(_box(segment), 0, segment) for segment in first]
    tagged += [(_box(segment), 1, segment) for segment in second]
    tagged.sort(key=lambda entry: entry[0][0])
    count = len(tagged)
    for position in range(count):
        box, side, segment = tagged[position]
        following = position + 1
        while following < count:
            candidate, other_side, other = tagged[following]
            if candidate[0] > box[1]:
                break
            if other_side != side and _y_overlap(box, candidate):
                yield (segment, other) if side == 0 else (other, segment)
            following += 1
