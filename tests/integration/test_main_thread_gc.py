"""The desktop collects reference cycles on the GUI thread only."""

import gc

import pytest


def test_collector_disables_automatic_collection_and_collects_on_its_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.main_thread_gc import MainThreadGarbageCollector

    app = QApplication.instance() or QApplication([])
    was_enabled = gc.isenabled()
    gc.enable()
    collector = MainThreadGarbageCollector(app, interval_ms=10)
    try:
        assert not gc.isenabled()

        class Node:
            def __init__(self) -> None:
                self.other: object = self

        threshold = gc.get_threshold()[0]
        for _ in range(threshold + 10):
            Node()
        assert gc.get_count()[0] > threshold
        collector.check()
        assert gc.get_count()[0] < threshold
    finally:
        collector.stop()
        collector.deleteLater()
        if not was_enabled:
            gc.disable()
    assert gc.isenabled() or not was_enabled
