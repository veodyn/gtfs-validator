from __future__ import annotations

import gc
import resource
import time
from dataclasses import dataclass, field

PHASE_INPUT = "input"
PHASE_LOAD_TABLES = "loadTables"
PHASE_MULTI_FILE_VALIDATORS = "multiFileValidators"
PHASE_FEED_METADATA = "feedMetadata"


def _cpu_seconds(who: int) -> float:
    usage = resource.getrusage(who)
    return usage.ru_utime + usage.ru_stime


def _gc_collections() -> int:
    return sum(generation["collections"] for generation in gc.get_stats())


@dataclass(eq=False)
class PerformanceTracker:
    started: float
    last_lap: float = 0.0
    phases: dict[str, float] = field(default_factory=dict)
    own_cpu_at_start: float = 0.0
    workers_cpu_at_start: float = 0.0
    collections_at_start: int = 0
    collection_seconds: float = 0.0
    collection_began: float | None = None

    @classmethod
    def begin(cls) -> PerformanceTracker:
        return cls(started=time.monotonic())

    def input_ready(self) -> None:
        self.last_lap = self.started
        self.lap(PHASE_INPUT)
        self.own_cpu_at_start = _cpu_seconds(resource.RUSAGE_SELF)
        self.workers_cpu_at_start = _cpu_seconds(resource.RUSAGE_CHILDREN)
        self.collections_at_start = _gc_collections()
        gc.callbacks.append(self.on_collection)

    def lap(self, phase: str) -> None:
        now = time.monotonic()
        self.phases[phase] = self.phases.get(phase, 0.0) + now - self.last_lap
        self.last_lap = now

    def on_collection(self, stage: str, _info: dict) -> None:
        if stage == "start":
            self.collection_began = time.perf_counter()
        elif self.collection_began is not None:
            self.collection_seconds += time.perf_counter() - self.collection_began
            self.collection_began = None

    def stop(self) -> dict[str, object]:
        if self.on_collection in gc.callbacks:
            gc.callbacks.remove(self.on_collection)
        own_cpu = _cpu_seconds(resource.RUSAGE_SELF) - self.own_cpu_at_start
        workers_cpu = _cpu_seconds(resource.RUSAGE_CHILDREN) - self.workers_cpu_at_start
        return {
            "phaseWallTimeSeconds": dict(self.phases),
            "cpuTimeSeconds": own_cpu,
            "processCpuTimeSeconds": own_cpu + workers_cpu,
            "gcCount": _gc_collections() - self.collections_at_start,
            "gcTimeSeconds": self.collection_seconds,
        }
