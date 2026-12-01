from __future__ import annotations

from collections.abc import Iterator

TRANSFERS = "transfers.txt"
TRANSFER_TYPE = "transfer_type"
MIN_TRANSFER_TIME = "min_transfer_time"
MINIMUM_TIME = 2


def rows_missing_min_transfer_time(feed) -> Iterator[dict]:
    for row in feed.entity_rows(TRANSFERS):
        if row.get(TRANSFER_TYPE) == MINIMUM_TIME and row.get(MIN_TRANSFER_TIME) is None:
            yield row
