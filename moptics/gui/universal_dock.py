"""Analysefenster „Parameterkurve“ (Zemax Universal Plot 1D).

x: eine Zelle des Lens Data Editors oder ein Systemwert von Start bis Ende
in n Schritten; y: ein Strahloperand (REAX … RAGC, Ablenkung) oder die
Brennweite. Ausgabe als Kurve oder Liste, CSV-Export; Lücken (Strahl
abgebrochen) zeigen ihren Grund als Tooltip und in der Liste. Rechnet
neu, wenn sich das System ändert, wie die anderen Analysefenster.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QLabel,
    QPlainTextEdit, QPushButton, QSpinBox, QToolTip,
)

from ..design import i18n as dt
from ..design import universal as uv
from ..design.operands import RAY_OPERANDS, RayOperand
from .i18n import tr
from .views import AnalysisDock, fmt

try:                                     # nur zum Bezeichnen der Spalten
    from .lens_table import COLUMNS
    _COLUMN_TEXT = {key: text for text, key, _ in COLUMNS}
except Exception:  # noqa: BLE001
    _COLUMN_TEXT = {}


def _spin(lo, hi, val, dec=4):
    b = QDoubleSpinBox()
    b.setRange(lo, hi)
    b.setDecimals(dec)
    b.setValue(val)
    return b


class UniversalPlotDock(AnalysisDock):
    """Parameterkurve: Operand über einer frei gewählten Größe."""

    title = "Parameterkurve"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.title = tr("Parameterkurve")
        self.setWindowTitle(self.title)
        self.doc_getter = None           # liefert das aktuelle Dokument
        self.sweep: uv.SweepResult | None = None
        self._syncing = False
        g = QGridLayout()
        g.setContentsMargins(2, 2, 2, 2)
        # --- x ---
        g.addWidget(QLabel(tr("x:")), 0, 0)
        self.x_kind = QComboBox()
        self.x_kind.addItem(tr("Zelle"), "cell")
        self.x_kind.addItem(tr("Systemwert"), "system")
        g.addWidget(self.x_kind, 0, 1)
        self.x_row = QComboBox()
        self.x_row.setToolTip(tr("Zeile des Lens Data Editors"))
        g.addWidget(self.x_row, 0, 2)
        self.x_col = QComboBox()
        g.addWidget(self.x_col, 0, 3)
        g.addWidget(QLabel(tr("von")), 0, 4)
        self.x_start = _spin(-1e6, 1e6, 0.0)
        g.addWidget(self.x_start, 0, 5)
        g.addWidget(QLabel(tr("bis")), 0, 6)
        self.x_stop = _spin(-1e6, 1e6, 10.0)
        g.addWidget(self.x_stop, 0, 7)
        g.addWidget(QLabel(tr("Schritte")), 0, 8)
        self.x_steps = QSpinBox()
        self.x_steps.setRange(2, 2001)
        self.x_steps.setValue(41)
        g.addWidget(self.x_steps, 0, 9)
        # --- y ---
        g.addWidget(QLabel(tr("y:")), 1, 0)
        self.y_op = QComboBox()
        for key, (text, _unit) in RAY_OPERANDS.items():
            self.y_op.addItem(dt.render(text), key)
        self.y_op.addItem(dt.render(dt.Msg("operands.EFFL")), "EFFL")
        g.addWidget(self.y_op, 1, 1, 1, 2)
        self.y_surf = QSpinBox()
        self.y_surf.setRange(-1, 999)
        self.y_surf.setValue(-1)
        self.y_surf.setSpecialValueText(tr("Bild"))
        self.y_surf.setPrefix(tr("Fläche "))
        g.addWidget(self.y_surf, 1, 3)
        self.hx = _spin(-1, 1, 0.0, 3)
        self.hy = _spin(-1, 1, 0.0, 3)
        self.px = _spin(-1, 1, 0.0, 3)
        self.py = _spin(-1, 1, 0.0, 3)
        for col, (lab, w, tip) in enumerate((
                ("Hx", self.hx, tr("Feld x, normiert")),
                ("Hy", self.hy, tr("Feld y, normiert")),
                ("Px", self.px, tr("Pupille x, normiert")),
                ("Py", self.py, tr("Pupille y, normiert")))):
            w.setPrefix(lab + " ")
            w.setToolTip(tip)
            g.addWidget(w, 1, 4 + col)
        self.y_wave = QComboBox()
        self.y_wave.setToolTip(tr("Wellenlänge"))
        g.addWidget(self.y_wave, 1, 8, 1, 2)
        # --- Ausgabe ---
        self.as_list = QCheckBox(tr("Als Liste"))
        g.addWidget(self.as_list, 2, 1)
        self.btn_csv = QPushButton(tr("Als CSV speichern …"))
        self.btn_csv.clicked.connect(self.export_csv)
        g.addWidget(self.btn_csv, 2, 2)
        g.setColumnStretch(10, 1)
        lay = self.widget().layout()
        lay.insertLayout(0, g)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setVisible(False)
        lay.insertWidget(2, self.text, 1)
        self.as_list.toggled.connect(self._toggle_list)
        self.x_kind.currentIndexChanged.connect(self._kind_changed)
        self.y_op.currentIndexChanged.connect(self._op_changed)
        for w in (self.x_row, self.x_col, self.y_op, self.y_wave):
            w.currentIndexChanged.connect(self._changed)
        for w in (self.x_start, self.x_stop, self.hx, self.hy, self.px,
                  self.py):
            w.editingFinished.connect(self._changed)
        for w in (self.x_steps, self.y_surf):
            w.editingFinished.connect(self._changed)
        self.canvas.mpl_connect("motion_notify_event", self._hover)
        self._fill_columns()
        self._op_changed()

    # --- Auswahl --------------------------------------------------------------
    def _doc(self):
        return self.doc_getter() if self.doc_getter is not None else None

    def _fill_columns(self) -> None:
        self._syncing = True
        try:
            self.x_col.clear()
            if self.x_kind.currentData() == "cell":
                for c in uv.cell_columns():
                    self.x_col.addItem(tr(_COLUMN_TEXT.get(c, c)), c)
            else:
                doc = self._doc()
                self.x_col.addItem(tr("Aperturwert"), ("aperture_value", 0))
                if doc is not None:
                    for k, _ in enumerate(doc.system.fields):
                        self.x_col.addItem(tr("Feld {n}").format(n=k + 1),
                                           ("field", k))
                    for k, _ in enumerate(doc.system.wavelengths):
                        self.x_col.addItem(
                            tr("Wellenlänge {n}").format(n=k + 1),
                            ("wavelength", k))
            self.x_row.setEnabled(self.x_kind.currentData() == "cell")
        finally:
            self._syncing = False

    def _sync(self, doc) -> None:
        """Zeilen und Wellenlängen ans Dokument anpassen."""
        self._syncing = True
        try:
            old = self.x_row.currentData()
            self.x_row.clear()
            for i, r in enumerate(doc.rows):
                self.x_row.addItem(f"{doc.label(i)}  {r.comment}".strip(),
                                   r.id)
            k = self.x_row.findData(old)
            self.x_row.setCurrentIndex(k if k >= 0 else min(
                1, self.x_row.count() - 1))
            w_old = self.y_wave.currentData()
            self.y_wave.clear()
            self.y_wave.addItem(tr("Hauptwellenlänge"), None)
            for k, (wl, _) in enumerate(doc.system.wavelengths):
                self.y_wave.addItem(f"{k + 1}: {fmt(wl, 4)} µm", k)
            k = self.y_wave.findData(w_old)
            self.y_wave.setCurrentIndex(max(k, 0))
        finally:
            self._syncing = False

    def _kind_changed(self, *_):
        self._fill_columns()
        self._changed()

    def _op_changed(self, *_):
        ray = self.y_op.currentData() != "EFFL"
        for w in (self.y_surf, self.hx, self.hy, self.px, self.py,
                  self.y_wave):
            w.setEnabled(ray)
        self._changed()

    def _changed(self, *_):
        if not self._syncing and self.result is not None and \
                self.isVisible():
            self.redraw()

    def set_parameter(self, kind: str, column, row_id: str | None = None,
                      start: float | None = None, stop: float | None = None,
                      steps: int | None = None) -> None:
        """Unabhängige Größe setzen (auch für Tests und Skripte)."""
        self._syncing = True
        try:
            self.x_kind.setCurrentIndex(self.x_kind.findData(kind))
        finally:
            self._syncing = False
        self._fill_columns()
        self._syncing = True
        try:
            if row_id is not None:
                self.x_row.setCurrentIndex(self.x_row.findData(row_id))
            k = next((i for i in range(self.x_col.count())
                      if self.x_col.itemData(i) == column), -1)
            self.x_col.setCurrentIndex(k)
            if start is not None:
                self.x_start.setValue(start)
            if stop is not None:
                self.x_stop.setValue(stop)
            if steps is not None:
                self.x_steps.setValue(steps)
        finally:
            self._syncing = False

    def set_operand(self, name: str, surface: int = -1, hx=0.0, hy=0.0,
                    px=0.0, py=0.0) -> None:
        self._syncing = True
        try:
            self.y_op.setCurrentIndex(self.y_op.findData(name))
            self.y_surf.setValue(surface)
            for w, v in ((self.hx, hx), (self.hy, hy), (self.px, px),
                         (self.py, py)):
                w.setValue(v)
        finally:
            self._syncing = False
        self._op_changed()

    def parameter(self):
        if self.x_kind.currentData() == "cell":
            return uv.CellParameter(self.x_row.currentData(),
                                    self.x_col.currentData())
        key, idx = self.x_col.currentData()
        return uv.SystemParameter(key, idx)

    def operand(self):
        name = self.y_op.currentData()
        if name == "EFFL":
            return "EFFL"
        return RayOperand(name, self.y_surf.value(), self.hx.value(),
                          self.hy.value(), self.px.value(), self.py.value(),
                          self.y_wave.currentData())

    # --- Rechnen und Zeichnen ---------------------------------------------------
    def show_result(self, result) -> None:
        doc = self._doc()
        if doc is not None:
            self._sync(doc)
        super().show_result(result)

    def _info_text(self) -> str:
        s = self.sweep
        if s is None:
            return ""
        n_gap = sum(1 for r in s.reasons if r)
        text = tr("{n} Werte in {t} s").format(n=len(s.x),
                                               t=fmt(s.seconds, 2))
        if n_gap:
            text += tr(", {k} ohne Wert (Grund: Mauszeiger auf die Lücke "
                       "oder Liste)").format(k=n_gap)
        return text

    def draw(self, result) -> None:
        doc = self._doc()
        ax = self.figure.add_subplot()
        if doc is None or self.x_row.currentData() is None:
            ax.set_axis_off()
            self.sweep = None
            return
        s = uv.sweep(doc, self.parameter(), self.x_start.value(),
                     self.x_stop.value(), self.x_steps.value(),
                     self.operand())
        self.sweep = s
        ax.plot(s.x, s.y, color="C0", lw=1.4, marker="." if len(s.x) <= 60
                else None)
        fail = np.array([bool(r) for r in s.reasons])
        if fail.any():
            ax.plot(s.x[fail], np.full(fail.sum(), 0.02), "|", color="C3",
                    ms=8, transform=ax.get_xaxis_transform(),
                    label=tr("kein Wert"))
            ax.legend(loc="best", fontsize=8)
        ax.set_xlabel(s.x_label)
        ax.set_ylabel(f"{s.y_label} / {s.y_unit}" if s.y_unit
                      else s.y_label)
        ax.grid(True, alpha=0.3)
        self.text.setPlainText(self._listing(s))

    def _listing(self, s) -> str:
        lines = [f"{s.x_label}\t{s.y_label} {s.y_unit}".rstrip()]
        for x, y, r in s.table():
            lines.append(f"{fmt(x, 6)}\t" + (r if math.isnan(y)
                                             else fmt(y, 8)))
        return "\n".join(lines)

    def _toggle_list(self, on: bool) -> None:
        self.text.setVisible(on)
        self.canvas.setVisible(not on)

    def _hover(self, ev) -> None:
        s = self.sweep
        if s is None or ev.inaxes is None or ev.xdata is None:
            return
        k = int(np.argmin(np.abs(s.x - ev.xdata)))
        if s.reasons[k]:
            QToolTip.showText(QCursor.pos(),
                              f"x = {fmt(s.x[k], 4)}: {s.reasons[k]}")
        else:
            QToolTip.hideText()

    def export_csv(self, path: str | None = None) -> str | None:
        if self.sweep is None:
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, tr("Parameterkurve als CSV speichern"),
                "parameterkurve.csv", tr("CSV-Datei (*.csv)"))
            if not path:
                return None
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(self.sweep.csv())
        return path


__all__ = ["UniversalPlotDock"]
