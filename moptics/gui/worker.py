"""Rechnen im Hintergrund: ein laufender und höchstens ein wartender Auftrag.

Ein Auftrag bekommt eine unabhängige Kopie des Dokuments (unveränderlicher
Stand einer Revision), baut daraus sein eigenes System und liefert ein
:class:`~moptics.design.analyses.AnalysisResult` zurück. Gezeichnet wird
nur im GUI-Thread (Signal ``finished``).
"""

from __future__ import annotations

import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ..design import analyses, fileio
from ..design.document import LensDocument


def snapshot(doc: LensDocument) -> LensDocument:
    """Unabhängige Kopie mit derselben Revision (ohne Rückgängig-Stapel)."""
    copy = fileio.from_dict(fileio.to_dict(doc))
    copy.revision = doc.revision
    return copy


class _Signals(QObject):
    done = Signal(object, object, int)  # Ergebnis, Fehlertext, Generation


class _Job(QRunnable):
    def __init__(self, doc: LensDocument, settings, signals: _Signals,
                 gen: int):
        super().__init__()
        self.gen = gen
        self.doc = doc
        self.settings = settings
        self.signals = signals
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            res = analyses.compute(self.doc, self.settings)
            self.signals.done.emit(res, None, self.gen)
        except Exception:  # noqa: BLE001
            self.signals.done.emit(None, traceback.format_exc(), self.gen)


class Calculator(QObject):
    """Startet Rechenaufträge; ``finished(result)`` kommt im GUI-Thread an,
    nur für Revisionen, die neuer sind als die zuletzt gemeldete."""

    finished = Signal(object)
    failed = Signal(str)
    busy_changed = Signal(bool)

    def __init__(self, parent=None, settings=None):
        super().__init__(parent)
        self.settings = settings or analyses.Settings()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self._signals = _Signals()
        self._signals.done.connect(self._done)
        self._running = False
        self._pending: LensDocument | None = None
        self._last_revision = -1
        self._gen = 0

    @property
    def busy(self) -> bool:
        return self._running

    def submit(self, doc: LensDocument) -> None:
        snap = snapshot(doc)
        if self._running:
            self._pending = snap            # ersetzt einen wartenden Auftrag
            return
        self._start(snap)

    def _start(self, snap: LensDocument) -> None:
        self._running = True
        self.busy_changed.emit(True)
        self.pool.start(_Job(snap, self.settings, self._signals, self._gen))

    def _done(self, res, error, gen) -> None:
        self._running = False
        if gen != self._gen:
            pass                            # Ergebnis eines alten Dokuments
        elif error is not None:
            self.failed.emit(error)
        elif res.revision > self._last_revision or self._pending is None:
            self._last_revision = max(self._last_revision, res.revision)
            self.finished.emit(res)
        if self._pending is not None:
            snap, self._pending = self._pending, None
            self._start(snap)
        else:
            self.busy_changed.emit(False)

    def reset(self) -> None:
        """Nach dem Laden eines neuen Dokuments (Revision beginnt bei 0)."""
        self._last_revision = -1
        self._gen += 1
        self._pending = None

    def wait(self, msecs: int = 30000) -> bool:
        return self.pool.waitForDone(msecs)
