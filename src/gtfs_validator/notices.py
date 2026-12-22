"""Notice primitives.

Mirrors upstream's notice model closely enough that reports are comparable:
severity ordinals and the code+ordinal grouping key are both load-bearing.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum, IntEnum, auto
from typing import NamedTuple


class Severity(IntEnum):
    """Matches upstream SeverityLevel declaration order; the ordinal is exported."""

    INFO = 0
    WARNING = 1
    ERROR = 2


class LoadStage(Enum):
    PARSE = auto()
    ENTITY = auto()
    INDEX = auto()
    TABLE = auto()


class LoadPlace(NamedTuple):
    filename: str
    stage: LoadStage


@dataclass(frozen=True, slots=True)
class Notice:
    code: str
    severity: Severity
    context: dict[str, object] = field(default_factory=dict)
    place: LoadPlace | None = field(default=None, compare=False)

    @property
    def mapping_key(self) -> str:
        """Upstream groups and sorts notices by code concatenated with the ordinal."""
        return f"{self.code}{self.severity.value}"

    @property
    def retention_key(self) -> RetentionKey:
        return self.mapping_key if self.place is None else (self.mapping_key, self.place)


RetentionKey = str | tuple[str, LoadPlace]


MAX_TOTAL_NOTICES = 200_000
MAX_NOTICES_PER_TYPE = 2_000
MAX_EXPORTS_PER_TYPE = 1_000


class NoticeContainer:
    """Collects notices under the same caps upstream applies.

    The per-type count is incremented for every notice, including ones that are
    not retained, because the exported ``totalNotices`` is the true count.
    """

    def __init__(
        self,
        max_total: int = MAX_TOTAL_NOTICES,
        max_per_type: int = MAX_NOTICES_PER_TYPE,
        max_exports_per_type: int = MAX_EXPORTS_PER_TYPE,
    ) -> None:
        self.max_total = max_total
        self.max_per_type = max_per_type
        self.max_exports_per_type = max_exports_per_type
        self._notices: list[Notice] = []
        self._counts: dict[str, int] = {}
        self._retained: dict[RetentionKey, int] = {}
        self._has_errors = False
        self._has_warnings = False
        self._error_count = 0

    def add(self, notice: Notice) -> None:
        key = notice.mapping_key
        if notice.severity is Severity.ERROR:
            self._has_errors = True
            self._error_count += 1
        elif notice.severity is Severity.WARNING:
            self._has_warnings = True

        self._counts[key] = self._counts.get(key, 0) + 1
        if self._claim_retention(key if notice.place is None else (key, notice.place)):
            self._retain(notice)

    def _retain(self, notice: Notice) -> None:
        self._notices.append(notice)

    def _claim_retention(self, retention_key: RetentionKey) -> bool:
        retained = self._retained.get(retention_key, 0)
        if retained >= self.max_per_type:
            return False
        if retained > 0 and len(self._notices) >= self.max_total:
            return False
        self._retained[retention_key] = retained + 1
        return True

    def observe_dropped(self, mapping_key: str, severity: Severity, count: int = 1) -> None:
        if severity is Severity.ERROR:
            self._has_errors = True
            self._error_count += count
        elif severity is Severity.WARNING:
            self._has_warnings = True
        self._counts[mapping_key] = self._counts.get(mapping_key, 0) + count

    def add_all(self, notices: Iterable[Notice]) -> None:
        for notice in notices:
            self.add(notice)

    def merge(self, other: NoticeContainer) -> None:
        self._tally(other)
        for notice in other._notices:
            if self._claim_retention(notice.mapping_key):
                self._notices.append(notice)

    def merge_at(self, place: LoadPlace, other: NoticeContainer) -> None:  # noqa: ARG002
        self.merge(other)

    def empty_with_same_caps(self) -> NoticeContainer:
        return NoticeContainer(self.max_total, self.max_per_type, self.max_exports_per_type)

    def _tally(self, other: NoticeContainer) -> None:
        for key, count in other._counts.items():
            self._counts[key] = self._counts.get(key, 0) + count
        self._has_errors = self._has_errors or other._has_errors
        self._has_warnings = self._has_warnings or other._has_warnings
        self._error_count += other._error_count

    def count_for(self, mapping_key: str) -> int:
        return self._counts.get(mapping_key, 0)

    def in_order(self) -> tuple[Notice, ...]:
        """The retained notices in insertion order.

        For the parallel loader's merge: a worker collects a table's notices in an
        uncapped container, and the main process replays them through `add` in the
        canonical file-visit order, so the real container's caps and counts end up
        exactly as one sequential stream would have left them.
        """
        return tuple(self._notices)

    def grouped(self) -> dict[str, list[Notice]]:
        """Mapping key to retained notices, keys sorted as upstream's tree map sorts."""
        groups: dict[str, list[Notice]] = {}
        for notice in self._notices:
            groups.setdefault(notice.mapping_key, []).append(notice)
        return {key: groups[key] for key in sorted(groups)}

    def has_errors(self) -> bool:
        return self._has_errors

    def error_count(self) -> int:
        """Total ERROR-level notices added, including ones not retained.

        type_row reads it before and after a row to tell whether that row
        produced an ERROR, which decides whether the row is stored and
        entity-validated, matching CsvFileLoader.
        """
        return self._error_count

    def has_warnings(self) -> bool:
        return self._has_warnings
