from __future__ import annotations

from gtfs_validator.rules.parallel_partition import (
    RULES_SHARING_ONE_DERIVATION,
    SLOWEST_FIRST_ON_REAL_FEEDS,
    rule_units,
)
from gtfs_validator.rules.registry import file_rules, load_rules


def registered_codes():
    load_rules()
    return [spec.code for spec in file_rules()]


def test_every_file_rule_is_dealt_exactly_once():
    codes = registered_codes()
    assert sorted(code for unit in rule_units(codes) for code in unit) == sorted(codes)


def test_rules_sharing_a_derivation_stay_together():
    units = [set(unit) for unit in rule_units(registered_codes())]
    for group in RULES_SHARING_ONE_DERIVATION:
        assert set(group) in units


def test_the_slowest_units_are_dealt_first():
    units = rule_units(registered_codes())
    leaders = [unit for unit in units if set(unit) & set(SLOWEST_FIRST_ON_REAL_FEEDS)]
    assert units[: len(leaders)] == leaders
    assert "stop_has_too_many_matches_for_shape" in units[0]


def test_the_hand_written_lists_name_only_registered_rules():
    codes = set(registered_codes())
    assert set(SLOWEST_FIRST_ON_REAL_FEEDS) <= codes
    assert {code for group in RULES_SHARING_ONE_DERIVATION for code in group} <= codes


def test_an_unregistered_group_member_is_left_out():
    assert rule_units(["unused_trip", "future_feed"]) == [["unused_trip"], ["future_feed"]]
