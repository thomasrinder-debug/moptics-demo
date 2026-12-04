"""Reiter „Apertur“ der Flächeneigenschaften (Zemax Surface Properties →
Aperture): Form, Maße und Dezentrierung einer
:class:`~moptics.design.aperture.SurfaceAperture`."""

from __future__ import annotations

from PySide6.QtCore import QT_TRANSLATE_NOOP
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from ..design.aperture import SurfaceAperture
from .i18n import tr

# Texte werden bei der Anzeige mit tr() übersetzt
KINDS = [(QT_TRANSLATE_NOOP("", "keine"), None),
         (QT_TRANSLATE_NOOP("", "Kreis bzw. Ring"), "CIRCULAR"),
         (QT_TRANSLATE_NOOP("", "Rechteck"), "RECT"),
         (QT_TRANSLATE_NOOP("", "Ellipse"), "ELLIPSE")]


def _spin(val: float, lo: float = 0.0) -> QDoubleSpinBox:
    b = QDoubleSpinBox()
    b.setRange(lo, 1e6)
    b.setDecimals(4)
    b.setValue(val)
    b.setSuffix(" mm")
    return b


class ApertureBox(QWidget):
    """Eingabe der Flächenapertur; :meth:`value` liefert sie oder None."""

    def __init__(self, ap: SurfaceAperture | None, sd: float | None = None,
                 parent=None):
        super().__init__(parent)
        ref = ap or SurfaceAperture(r_max=sd or 10.0, x_half=sd or 10.0,
                                    y_half=sd or 10.0)
        lay = QVBoxLayout(self)
        hint = QLabel(tr(
            "Die Flächenapertur beschneidet Strahlen außerhalb der Form und "
            "legt die gezeichnete Fläche fest (wie Zemax Surface "
            "Properties → Aperture). Ohne Flächenapertur wird nichts "
            "abgeschnitten; der Halbdurchmesser bestimmt dann nur "
            "Zeichnung und Randdicke."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        lay.addWidget(hint)
        form = QFormLayout()
        self.kind = QComboBox()
        for text, v in KINDS:
            self.kind.addItem(tr(text), v)
        self.kind.setCurrentIndex(max(self.kind.findData(
            ap.kind if ap else None), 0))
        self.r_min = _spin(ref.r_min)
        self.r_max = _spin(ref.r_max)
        self.x_half = _spin(ref.x_half)
        self.y_half = _spin(ref.y_half)
        self.dx = _spin(ref.decenter_x, -1e6)
        self.dy = _spin(ref.decenter_y, -1e6)
        form.addRow(tr("Form:"), self.kind)
        form.addRow(tr("Innenradius:"), self.r_min)
        form.addRow(tr("Außenradius:"), self.r_max)
        form.addRow(tr("Halbbreite x:"), self.x_half)
        form.addRow(tr("Halbhöhe y:"), self.y_half)
        form.addRow(tr("Dezentrierung x:"), self.dx)
        form.addRow(tr("Dezentrierung y:"), self.dy)
        self.form = form
        lay.addLayout(form)
        lay.addStretch(1)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self._kind_changed()

    def _kind_changed(self, *_):
        k = self.kind.currentData()
        for w, on in ((self.r_min, k == "CIRCULAR"),
                      (self.r_max, k == "CIRCULAR"),
                      (self.x_half, k in ("RECT", "ELLIPSE")),
                      (self.y_half, k in ("RECT", "ELLIPSE")),
                      (self.dx, k is not None), (self.dy, k is not None)):
            w.setEnabled(on)

    def value(self) -> SurfaceAperture | None:
        """Eingegebene Apertur; ValueError bei unzulässigen Werten."""
        k = self.kind.currentData()
        if k is None:
            return None
        ap = SurfaceAperture(k, self.r_min.value(), self.r_max.value(),
                             self.x_half.value(), self.y_half.value(),
                             self.dx.value(), self.dy.value())
        ap.validate()
        return ap


__all__ = ["ApertureBox"]
