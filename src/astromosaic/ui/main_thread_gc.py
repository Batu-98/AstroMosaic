"""Run Python's cyclic garbage collector on the GUI thread only.

Automatic collection runs on whichever thread happens to allocate. When a
worker thread collects a reference cycle that holds a Qt object created on the
GUI thread, Qt destroys that object off its thread and the process can crash.
The desktop therefore turns automatic collection off and collects from a timer
on the GUI thread.
"""

import gc

from PySide6.QtCore import QObject, QTimer

_INTERVAL_MS = 500


class MainThreadGarbageCollector(QObject):
    """Disable automatic collection and collect from a GUI-thread timer."""

    def __init__(self, parent: QObject | None = None, interval_ms: int = _INTERVAL_MS) -> None:
        super().__init__(parent)
        self._thresholds = gc.get_threshold()
        gc.disable()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.check)
        self._timer.start(interval_ms)

    def check(self) -> None:
        """Collect the generations whose allocation counts passed their thresholds."""
        first, second, third = gc.get_count()
        if first > self._thresholds[0]:
            generation = 0
            if second > self._thresholds[1]:
                generation = 1
                if third > self._thresholds[2]:
                    generation = 2
            gc.collect(generation)

    def stop(self) -> None:
        """Stop the timer and restore automatic collection."""
        self._timer.stop()
        gc.enable()
