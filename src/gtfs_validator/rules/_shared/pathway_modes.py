from __future__ import annotations

from collections.abc import Iterator

PATHWAYS = "pathways.txt"
WALKWAY = 1
STAIRS = 2
MOVING_SIDEWALK = 3
ESCALATOR = 4
ELEVATOR = 5
FARE_GATE = 6
EXIT_GATE = 7
RECOGNIZED_MODES = frozenset(range(WALKWAY, EXIT_GATE + 1))
MODES_RECOMMENDING_LENGTH = frozenset({WALKWAY, FARE_GATE, EXIT_GATE})
MODES_RECOMMENDING_STAIR_COUNT = frozenset({STAIRS})
MODES_RECOMMENDING_TRAVERSAL_TIME = frozenset({MOVING_SIDEWALK, ESCALATOR, ELEVATOR})
MODES_ALLOWING_MAX_SLOPE = frozenset({WALKWAY, MOVING_SIDEWALK})
RECOMMENDED_FIELDS_BY_MODES = (
    ("length", MODES_RECOMMENDING_LENGTH),
    ("stair_count", MODES_RECOMMENDING_STAIR_COUNT),
    ("traversal_time", MODES_RECOMMENDING_TRAVERSAL_TIME),
)


def recognized_mode(pathway: dict) -> int | None:
    mode = pathway.get("pathway_mode")
    return mode if mode in RECOGNIZED_MODES else None


def missing_recommended_fields(pathway: dict) -> Iterator[str]:
    mode = recognized_mode(pathway)
    if mode is None:
        return
    for field, modes in RECOMMENDED_FIELDS_BY_MODES:
        if mode in modes and pathway.get(field) is None:
            yield field


def has_irrelevant_max_slope(pathway: dict) -> bool:
    mode = recognized_mode(pathway)
    if mode is None or mode in MODES_ALLOWING_MAX_SLOPE:
        return False
    max_slope = pathway.get("max_slope")
    return max_slope is not None and max_slope != 0
