"""Reiter „Gitter“ und „ABCD“ der Flächeneigenschaften (Kern K9a).

:class:`GratingBox`: Linien pro µm T oder Gitterkonstante g = 1/T in µm,
Beugungsordnung M. :class:`AbcdBox`: Matrix je Richtung, wahlweise in der
Zemax-Schreibweise (x, ω) oder in der Vorlesungskonvention DIN 1335 (h, σ)
mit σ = −u; gespeichert wird immer Zemax (Umrechnung in
:mod:`moptics.design.abcd`). :meth:`values` liefert ``{Spalte: Wert}``
für das Dokument.
"""

from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QLabel,
    QVBoxLayout, QWidget,
)

from ..design import abcd
from ..design.document import ABCD_COLUMNS
from .i18n import tr


def _spin(val: float, lo=-1e9, hi=1e9, dec=8) -> QDoubleSpinBox:
    b = QDoubleSpinBox()
    b.setRange(lo, hi)
    b.setDecimals(dec)
    b.setValue(float(val))
    return b


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color: gray;")
    return lab


class GratingBox(QWidget):
    """Gitter: T (Linien/µm) bzw. g (µm) und Ordnung M."""

    def __init__(self, row, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.addWidget(_hint(tr(
            "Strichgitter wie Zemax „Diffraction Grating“: Striche parallel "
            "zur lokalen x-Achse, Gittergleichung n′ sin θ′ = n sin θ + M λ T. "
            "Mit Glas MIRROR ein Reflexionsgitter. Andere Strichrichtung über "
            "einen Coordinate Break davor.")))
        form = QFormLayout()
        t = float(row.lines_per_um.value)
        self.t = _spin(t, 0.0, 1e4, 8)
        self.t.setSuffix(tr(" Linien/µm"))
        self.g = _spin(1.0 / t if t else 0.0, 0.0, 1e6, 6)
        self.g.setSuffix(" µm")
        self.g.setToolTip(tr("Gitterkonstante g = 1/T"))
        self.m = _spin(float(row.grating_order.value), -1e3, 1e3, 3)
        form.addRow(tr("Linien pro µm T:"), self.t)
        form.addRow(tr("Gitterkonstante g:"), self.g)
        form.addRow(tr("Beugungsordnung M:"), self.m)
        lay.addLayout(form)
        lay.addStretch(1)
        self._busy = False
        self.t.valueChanged.connect(self._from_t)
        self.g.valueChanged.connect(self._from_g)

    def _from_t(self, v):
        if not self._busy:
            self._busy = True
            self.g.setValue(1.0 / v if v else 0.0)
            self._busy = False

    def _from_g(self, v):
        if not self._busy:
            self._busy = True
            self.t.setValue(1.0 / v if v else 0.0)
            self._busy = False

    def values(self) -> dict:
        return {"lines_per_um": self.t.value(),
                "grating_order": self.m.value()}


class AbcdBox(QWidget):
    """ABCD-Matrix je Richtung, Eingabe in Zemax- oder DIN-Schreibweise."""

    def __init__(self, row, parent=None):
        super().__init__(parent)
        self._zemax = [float(row.cell(c).value) for c in ABCD_COLUMNS]
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.conv = QComboBox()
        self.conv.addItem(tr("Zemax (x, ω), ω = Steigung"), "ZEMAX")
        self.conv.addItem(tr("Vorlesung DIN 1335 (h, σ), σ = −u"), "DIN")
        form.addRow(tr("Schreibweise:"), self.conv)
        lay.addLayout(form)
        self.info = _hint("")
        lay.addWidget(self.info)
        grid = QGridLayout()
        self.spins = []
        for j, axis in enumerate(("x", "y")):
            grid.addWidget(QLabel(axis), 0, 1 + 2 * j, 1, 2)
            for k, name in enumerate("ABCD"):
                s = _spin(0.0)
                self.spins.append(s)
                grid.addWidget(QLabel(name + axis), 1 + k, 2 * j)
                grid.addWidget(s, 1 + k, 2 * j + 1)
        lay.addLayout(grid)
        self.same = QCheckBox(tr("y wie x (rotationssymmetrisch)"))
        self.same.setChecked(self._zemax[:4] == self._zemax[4:])
        lay.addWidget(self.same)
        self.result = _hint("")
        lay.addWidget(self.result)
        lay.addStretch(1)
        self._conv = "ZEMAX"
        self._show()
        self.conv.currentIndexChanged.connect(self._conv_changed)
        self.same.toggled.connect(self._same_changed)
        for s in self.spins:
            s.valueChanged.connect(self._edited)
        self._same_changed(self.same.isChecked())

    # --- Umrechnung -----------------------------------------------------------
    def _read(self) -> list:
        """Matrix in Zemax-Schreibweise aus den Feldern."""
        v = [s.value() for s in self.spins]
        x = abcd.convert(v[:4], self._conv, "ZEMAX")
        y = x if self.same.isChecked() else abcd.convert(v[4:], self._conv,
                                                         "ZEMAX")
        return [*x, *y]

    def _show(self) -> None:
        x = abcd.convert(self._zemax[:4], "ZEMAX", self._conv)
        y = abcd.convert(self._zemax[4:], "ZEMAX", self._conv)
        for s, v in zip(self.spins, (*x, *y)):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)
        if self._conv == "DIN":
            self.info.setText(tr(
                "Gilt: Vorlesung DIN 1335, (h′, σ′) = [[A, B], [C, D]] (h, σ) "
                "mit σ = −u. Gespeichert wird in Zemax-Schreibweise: B und C "
                "wechseln das Vorzeichen. Dünne Linse: C = +1/f′."))
        else:
            self.info.setText(tr(
                "Gilt: Zemax, (x′, ω′) = [[A, B], [C, D]] (x, ω), ω Steigung "
                "gegen die Laufrichtung. Dünne Linse: C = −1/f′, Strecke L: "
                "B = L. Die Brechzahl steht nicht in der Matrix (det = n/n′)."))
        self._update_result()

    def _update_result(self) -> None:
        f = abcd.focal_length(self._zemax[4:])
        det = abcd.determinant(self._zemax[4:])
        ftxt = "∞" if math.isinf(f) else f"{f:.6g} mm"
        self.result.setText(tr("y: f′ = −1/C = {f}, det = {det}").format(
            f=ftxt, det=f"{det:.6g}"))

    def _conv_changed(self, *_):
        self._zemax = self._read()
        self._conv = self.conv.currentData()
        self._show()

    def _same_changed(self, on: bool) -> None:
        for s in self.spins[4:]:
            s.setEnabled(not on)
        self._edited()

    def _edited(self, *_):
        self._zemax = self._read()
        if self.same.isChecked():
            for s, v in zip(self.spins[4:], self.spins[:4]):
                s.blockSignals(True)
                s.setValue(v.value())
                s.blockSignals(False)
        self._update_result()

    def set_convention(self, conv: str) -> None:
        self.conv.setCurrentIndex(self.conv.findData(conv))

    def values(self) -> dict:
        return dict(zip(ABCD_COLUMNS, self._read()))


__all__ = ["AbcdBox", "GratingBox"]
