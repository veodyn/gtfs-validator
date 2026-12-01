from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.pathway_modes import PATHWAYS, has_irrelevant_max_slope
from gtfs_validator.rules.registry import rule

CODE = "irrelevant_max_slope_set_for_pathway_mode"


@rule(code=CODE, severity=Severity.WARNING, filename=PATHWAYS)
def check(pathway: dict, ctx: Context) -> Iterator[Notice]:
    if not has_irrelevant_max_slope(pathway):
        return
    yield Notice(
        CODE,
        Severity.WARNING,
        {
            "csvRowNumber": pathway["_row_number"],
            "pathwayId": pathway.get("pathway_id"),
            "pathwayMode": pathway["pathway_mode"],
            "maxSlope": pathway["max_slope"],
        },
    )
