"""Run Python's cyclic garbage collector on the GUI thread only.

By default the collector runs on whichever thread happens to allocate. When an
analysis thread collects the widgets and timers of a finished live run, Qt
objects are destroyed outside the thread they live in and the process crashes.
"""

from __future__ import annotations

import gc

from PySide6.QtCore import QCoreApplication, QObject, QTimer


class _GuiGc(QObject):
    PERIOD_MS = 100

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.setObjectName("gui-gc")
        self.thresholds = gc.get_threshold()
        gc.disable()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(self.PERIOD_MS)

    def check(self) -> None:
        """The interpreter's own policy: oldest generation over its threshold first."""
        counts = gc.get_count()
        for gen in (2, 1, 0):
            if counts[gen] > self.thresholds[gen]:
                gc.collect(gen)
                return


def ensure_gui_gc() -> None:
    app = QCoreApplication.instance()
    if app is not None and app.findChild(QObject, "gui-gc") is None:
        app._gui_gc = _GuiGc(app)                            # keep the Python side alive too
