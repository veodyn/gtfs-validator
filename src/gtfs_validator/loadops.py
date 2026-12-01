from __future__ import annotations

import sys

from gtfs_validator.notices import NoticeContainer

_UNCAPPED = sys.maxsize


class _RecordingContainer(NoticeContainer):
    """A worker-side container that records the loader's op stream for replay."""

    def __init__(self, destination_caps: tuple[int, int]) -> None:
        super().__init__(_UNCAPPED, 0, _UNCAPPED)
        self.ops: list[tuple | list] = []
        _, self._cap_per_type = destination_caps
        self._adds_recorded: dict[str, int] = {}
        self._count_refs: dict[str, list] = {}

    def add(self, notice) -> None:
        super().add(notice)
        key = notice.mapping_key
        recorded = self._adds_recorded.get(key, 0)
        if recorded >= self._cap_per_type:
            ref = self._count_refs.get(key)
            if ref is not None:
                ref[3] += 1
            else:
                ref = ["counts", key, notice.severity, 1]
                self._count_refs[key] = ref
                self.ops.append(ref)
        else:
            self._adds_recorded[key] = recorded + 1
            self.ops.append(("add", notice))

    def merge(self, other) -> None:
        super().merge(other)
        self.ops.append(
            (
                "merge",
                (
                    tuple(other._notices),
                    dict(other._counts),
                    other._has_errors,
                    other._has_warnings,
                    other._error_count,
                ),
            )
        )


def _replay(notices: NoticeContainer, ops: list[tuple | list]) -> None:
    """Apply one table's recorded ops to the real container, in order."""
    for op in ops:
        kind = op[0]
        if kind == "add":
            notices.add(op[1])
        elif kind == "counts":
            notices.observe_dropped(op[1], op[2], op[3])
        else:
            retained, counts, has_errors, has_warnings, error_count = op[1]
            source = NoticeContainer(_UNCAPPED, _UNCAPPED, _UNCAPPED)
            source._notices = list(retained)
            source._counts = counts
            source._has_errors = has_errors
            source._has_warnings = has_warnings
            source._error_count = error_count
            notices.merge(source)
