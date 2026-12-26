"""Counts of the per-panel steps a render computed or reused, for tests and reports."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from threading import Lock
from typing import Literal

type StepOrigin = Literal["computed", "memory", "disk"]


@dataclass(frozen=True, slots=True)
class StepCounts:
    """How often each step was computed, or its result reused from memory or disk."""

    counts: tuple[tuple[str, StepOrigin, int], ...] = ()  # sorted, without zero counts

    def of(self, step: str, origin: StepOrigin) -> int:
        return sum(count for name, source, count in self.counts if (name, source) == (step, origin))

    def since(self, earlier: StepCounts) -> StepCounts:
        """The steps recorded after ``earlier`` was taken in the same process."""
        rest = ((s, o, count - earlier.of(s, o)) for s, o, count in self.counts)
        return StepCounts(tuple(item for item in rest if item[2]))


_lock = Lock()
_totals: Counter[tuple[str, StepOrigin]] = Counter()


def record_step(step: str, origin: StepOrigin) -> None:
    with _lock:
        _totals[step, origin] += 1


def step_counts() -> StepCounts:
    """The totals of this process so far."""
    with _lock:
        return StepCounts(tuple((s, o, count) for (s, o), count in sorted(_totals.items())))
