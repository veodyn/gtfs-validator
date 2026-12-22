"""How the parallel runner divides its work, and the indexes it wants first.

Split from `parallel_runner` when the two together passed the file-size limit. The
division is by responsibility: everything here decides *who runs what*, and none of
it touches a row or a notice, so it cannot move output, only speed.
"""

from __future__ import annotations

from itertools import pairwise

SHAPE_MATCHING_RULES = (
    "stop_has_too_many_matches_for_shape",
    "stop_too_far_from_shape",
    "stops_match_shape_out_of_order",
    "stop_too_far_from_shape_using_user_distance",
)
RULES_SHARING_ONE_DERIVATION = (
    SHAPE_MATCHING_RULES,
    ("fast_travel_between_consecutive_stops", "fast_travel_between_far_stops"),
    (
        "stop_time_with_arrival_before_previous_departure_time",
        "stop_time_with_only_arrival_or_departure_time",
        "too_many_consecutive_stop_times_with_same_time",
        "missing_trip_edge",
    ),
    (
        "location_with_unexpected_stop_time",
        "stop_without_stop_time",
        "unsorted_stop_times",
        "unused_trip",
    ),
    (
        "big_gap_in_service",
        "future_calendar",
        "feed_valid_beyond_total_service_window",
        "service_window_outside_feed_period",
        "service_extends_far_in_the_future",
    ),
    (
        "missing_required_field",
        "translation_unexpected_value",
        "translation_foreign_key_violation",
        "translation_unknown_table_name",
    ),
    (
        "feed_info_lang_and_agency_lang_mismatch",
        "inconsistent_agency_lang",
        "inconsistent_agency_timezone",
        "missing_required_agency_id",
        "missing_recommended_field",
    ),
    (
        "pathway_to_stop_with_access_outside_of_station_pathways",
        "pathway_dangling_generic_node",
        "pathway_to_wrong_location_type",
        "pathway_to_platform_with_boarding_areas",
        "pathway_unreachable_location",
    ),
)


# The keyed reads the rules make on any real feed, pre-indexed by the main process
# before the pool spawns: a worker's connection is read-only, so its create_index is
# a no-op, and an unhinted column costs a scan rather than an error. Keep this list
# in step with the columns rules seek on; the determinism gate stays correct either
# way, only speed moves.
HOT_INDEXES = (
    ("stop_times.txt", "trip_id"),
    ("shapes.txt", "shape_id"),
    ("trips.txt", "trip_id"),
    ("trips.txt", "shape_id"),
    ("trips.txt", "route_id"),
    ("trips.txt", "service_id"),
    ("trips.txt", "block_id"),
    ("stops.txt", "stop_id"),
    ("stops.txt", "parent_station"),
    ("stops.txt", "zone_id"),
)


SLOWEST_FIRST_ON_REAL_FEEDS = (
    "stop_has_too_many_matches_for_shape",
    "fast_travel_between_consecutive_stops",
    "location_with_unexpected_stop_time",
    "trip_headsign_matches_intermediate_stop",
    "block_trips_with_overlapping_stop_times",
    "duplicate_trips",
    "stop_time_with_arrival_before_previous_departure_time",
    "stop_time_with_only_arrival_or_departure_time",
    "too_many_consecutive_stop_times_with_same_time",
    "missing_trip_edge",
    "trip_distance_exceeds_shape_distance",
    "trip_distance_exceeds_shape_distance_below_threshold",
    "trip_with_shape_dist_traveled_but_no_shape_distances",
    "decreasing_shape_distance",
    "equal_shape_distance_same_coordinates",
    "equal_shape_distance_diff_coordinates",
    "equal_shape_distance_diff_coordinates_distance_below_threshold",
    "point_near_origin",
    "point_near_pole",
    "unused_shape",
    "single_shape_point",
    "decreasing_or_equal_stop_time_distance",
    "foreign_key_violation",
    "stop_without_zone_id",
)


def piece_count(rows: int, workers: int, split_threshold_rows: int) -> int:
    if rows < split_threshold_rows:
        return 1
    return min(workers * 2, max(2, rows // split_threshold_rows))


def contiguous_slices(items: list, pieces: int) -> list[list]:
    if not items:
        return []
    pieces = min(pieces, len(items))
    bounds = [len(items) * index // pieces for index in range(pieces + 1)]
    return [items[low:high] for low, high in pairwise(bounds)]


def rule_units(codes: list[str]) -> list[list[str]]:
    registered = set(codes)
    shared = [
        [code for code in group if code in registered] for group in RULES_SHARING_ONE_DERIVATION
    ]
    grouped = {code for group in shared for code in group}
    units = [group for group in shared if group]
    units += [[code] for code in codes if code not in grouped]
    rank = {code: position for position, code in enumerate(SLOWEST_FIRST_ON_REAL_FEEDS)}
    return sorted(units, key=lambda unit: min(rank.get(code, len(rank)) for code in unit))
