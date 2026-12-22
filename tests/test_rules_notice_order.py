from __future__ import annotations

import pytest

from test_rules_foreign_key import ROUTES, fire
from test_rules_merged_sources import AGENCY_ID_CODE, report_for

NETWORKS = [{"_row_number": 2, "network_id": "N1"}]
FROM = "from_network_id"
TO = "to_network_id"
EXPORT_CAP = 1_000


def join_rule(row_number, **network_ids):
    return {"_row_number": row_number, **network_ids}


def dangling_ends(join_rules):
    tables = {
        "routes.txt": ROUTES,
        "networks.txt": NETWORKS,
        "fare_leg_join_rules.txt": join_rules,
    }
    return [(row["csvRowNumber"], row["childFieldName"]) for row in fire(tables)]


@pytest.mark.parametrize(
    ("join_rules", "expected"),
    [
        pytest.param(
            [join_rule(k, from_network_id=f"F{k}", to_network_id=f"T{k}") for k in (2, 3)],
            [(2, FROM), (2, TO), (3, FROM), (3, TO)],
            id="both_ends_dangle_on_every_row",
        ),
        pytest.param(
            [
                join_rule(2, from_network_id="N1", to_network_id="T2"),
                join_rule(3, from_network_id="F3", to_network_id="N1"),
                join_rule(4, from_network_id=None, to_network_id="T4"),
                join_rule(5, from_network_id="F5", to_network_id="T5"),
            ],
            [(2, TO), (3, FROM), (4, TO), (5, FROM), (5, TO)],
            id="ends_dangle_on_different_rows",
        ),
        pytest.param(
            [join_rule(2, to_network_id="T2"), join_rule(3, to_network_id="T3")],
            [(2, TO), (3, TO)],
            id="from_column_undeclared",
        ),
    ],
)
def test_one_join_rule_validator_reports_its_rows_in_file_order(join_rules, expected):
    assert dangling_ends(join_rules) == expected


def test_references_owned_by_separate_validators_are_not_interleaved_by_row():
    attributions = [
        {"_row_number": k, "agency_id": f"A{k}", "route_id": f"GHOST{k}"} for k in (2, 3)
    ]
    reported = fire({"routes.txt": ROUTES, "attributions.txt": attributions})
    assert [(row["childFieldName"], row["csvRowNumber"]) for row in reported] == [
        ("agency_id", 2),
        ("agency_id", 3),
        ("route_id", 2),
        ("route_id", 3),
    ]


def test_the_samples_kept_above_the_cap_alternate_between_join_rule_ends_end_to_end(tmp_path):
    lines = "".join(f"F{k},T{k}\n" for k in range(EXPORT_CAP))
    notices = report_for(
        tmp_path,
        {
            "routes.txt": "route_id,route_short_name,route_type\nR1,1,3\n",
            "networks.txt": "network_id\nN1\n",
            "fare_leg_join_rules.txt": f"{FROM},{TO}\n{lines}",
        },
    )
    kept = [
        (sample["csvRowNumber"], sample["childFieldName"])
        for sample in notices["foreign_key_violation"]
    ]
    rows_kept = range(2, 2 + EXPORT_CAP // 2)
    assert kept == [(row, end) for row in rows_kept for end in (FROM, TO)]


def test_the_samples_kept_above_the_cap_include_every_agency_row_end_to_end(tmp_path):
    routes = "".join(f"R{k},{k},3\n" for k in range(EXPORT_CAP + 1))
    notices = report_for(
        tmp_path,
        {
            "agency.txt": "agency_name,agency_url,agency_timezone\n"
            "Solo,http://a.com,America/New_York\n"
            "Duo,http://b.com,America/New_York\n",
            "routes.txt": f"route_id,route_short_name,route_type\n{routes}",
        },
    )
    kept = [(sample["filename"], sample["csvRowNumber"]) for sample in notices[AGENCY_ID_CODE]]
    assert kept == [
        ("agency.txt", 2),
        ("agency.txt", 3),
        *(("routes.txt", row) for row in range(2, EXPORT_CAP)),
    ]
