"""Dialoge zu Spiegeln und Koordinatentransformationen.

- :class:`SurfaceDialog`: Flächeneigenschaften, Reiter Tilt/Decenter und
  Apertur (Zemax Surface Properties, Handbuch S. 84 f.).
- :class:`FoldMirrorDialog`: Faltspiegel einfügen (Add Fold Mirror).
- :class:`TiltElementsDialog`: Flächen verkippen/dezentrieren
  (Tilt/Decenter Elements).
- :class:`ReverseDialog`: Flächen umkehren (Reverse Elements).

Die Dialoge ändern das Dokument nicht selbst; sie liefern die Eingaben, das
Hauptfenster ruft :mod:`moptics.design.lens_tools` bzw.
:meth:`LensDocument.set_tilt` auf.
"""

from __future__ import annotations

from PySide6.QtCore import QT_TRANSLATE_NOOP
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGroupBox, QLabel, QTabWidget, QVBoxLayout, QWidget,
)

from ..design.document import (
    LensDocument, SurfaceTilt, TiltDecenter,
)
from .i18n import tr

# Texte werden bei der Anzeige mit tr() übersetzt
_ORDER = [(QT_TRANSLATE_NOOP("", "Decenter, dann Tilt x, y, z"), 0),
          (QT_TRANSLATE_NOOP("", "Tilt z, y, x, dann Decenter"), 1)]


def _spin(lo, hi, val=0.0, dec=4, suffix=""):
    b = QDoubleSpinBox()
    b.setRange(lo, hi)
    b.setDecimals(dec)
    b.setValue(val)
    if suffix:
        b.setSuffix(suffix)
    return b


class TiltDecenterBox(QGroupBox):
    """Eingabe einer :class:`TiltDecenter`."""

    def __init__(self, title: str, td: TiltDecenter | None = None,
                 parent=None):
        super().__init__(title, parent)
        td = td or TiltDecenter()
        form = QFormLayout(self)
        self.dx = _spin(-1e5, 1e5, td.decenter_x, suffix=" mm")
        self.dy = _spin(-1e5, 1e5, td.decenter_y, suffix=" mm")
        self.tx = _spin(-360, 360, td.tilt_x, suffix=" °")
        self.ty = _spin(-360, 360, td.tilt_y, suffix=" °")
        self.tz = _spin(-360, 360, td.tilt_z, suffix=" °")
        self.order = QComboBox()
        for text, v in _ORDER:
            self.order.addItem(tr(text), v)
        self.order.setCurrentIndex(td.order)
        form.addRow("Decenter X:", self.dx)
        form.addRow("Decenter Y:", self.dy)
        form.addRow("Tilt X:", self.tx)
        form.addRow("Tilt Y:", self.ty)
        form.addRow("Tilt Z:", self.tz)
        form.addRow(tr("Reihenfolge:"), self.order)

    def value(self) -> TiltDecenter:
        return TiltDecenter(self.dx.value(), self.dy.value(), self.tx.value(),
                            self.ty.value(), self.tz.value(),
                            int(self.order.currentData()))


class SurfaceDialog(QDialog):
    """Flächeneigenschaften; bisher ein Reiter Tilt/Decenter."""

    AFTER = [(QT_TRANSLATE_NOOP("", "Explizit"), "EXPLICIT"),
             (QT_TRANSLATE_NOOP("", "Pickup: wie „vor“ der Quelle"),
              "PICKUP"),
             (QT_TRANSLATE_NOOP("", "Umkehrung von „vor“ der Quelle"),
              "REVERSE")]

    def __init__(self, doc: LensDocument, row_id: str, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.row_id = row_id
        i = doc.index_of(row_id)
        self.setWindowTitle(tr("Fläche {flaeche}: Eigenschaften").format(
            flaeche=doc.label(i)))
        t = doc.row(row_id).tilt or SurfaceTilt()
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        page = QWidget()
        pl = QVBoxLayout(page)
        hint = QLabel(tr("Verkippt und verschiebt die Fläche ohne eigene "
                         "Coordinate-Break-Zeilen (wie Zemax Surface "
                         "Properties → Tilt/Decenter). Die Dicke gilt "
                         "entlang der z-Achse nach „nach der Fläche“. Diese "
                         "Werte lassen sich nicht optimieren; dafür "
                         "Coordinate Breaks verwenden."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        pl.addWidget(hint)
        self.before = TiltDecenterBox(tr("Vor der Fläche"), t.before)
        pl.addWidget(self.before)
        g = QGroupBox(tr("Nach der Fläche"))
        gl = QVBoxLayout(g)
        form = QFormLayout()
        self.mode = QComboBox()
        for text, v in self.AFTER:
            self.mode.addItem(tr(text), v)
        self.mode.setCurrentIndex([v for _, v in self.AFTER].index(
            t.after_mode))
        self.source = QComboBox()
        self.source.addItem(tr("diese Fläche"), None)
        for j in range(1, i):
            r = doc.rows[j]
            if r.kind != "COORDBRK" and r.tilt is not None:
                self.source.addItem(f"{doc.label(j)}  {r.comment}", r.id)
        k = self.source.findData(t.after_source)
        self.source.setCurrentIndex(max(k, 0))
        form.addRow(tr("Art:"), self.mode)
        form.addRow(tr("Quelle:"), self.source)
        gl.addLayout(form)
        self.after = TiltDecenterBox(tr("Werte (nur explizit)"), t.after)
        gl.addWidget(self.after)
        pl.addWidget(g)
        tabs.addTab(page, "Tilt/Decenter")
        from .aperture_box import ApertureBox
        row = doc.row(row_id)
        self.aperture_box = ApertureBox(row.aperture, row.semi_diameter)
        tabs.addTab(self.aperture_box, tr("Apertur"))
        from .special_box import AbcdBox, GratingBox
        self.special_box = None             # Gitter bzw. ABCD (K9a)
        if row.kind == "GRATING":
            self.special_box = GratingBox(row)
            tabs.insertTab(0, self.special_box, tr("Gitter"))
        elif row.kind == "ABCD":
            self.special_box = AbcdBox(row)
            tabs.insertTab(0, self.special_box, "ABCD")
        if self.special_box is not None:
            tabs.setCurrentIndex(0)
        self.tabs = tabs
        lay.addWidget(tabs)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel
                              | QDialogButtonBox.Reset)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.Reset).setText(tr("Alles 0"))
        bb.button(QDialogButtonBox.Reset).clicked.connect(self._reset)
        lay.addWidget(bb)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self._mode_changed()

    def _mode_changed(self, *_):
        explicit = self.mode.currentData() == "EXPLICIT"
        self.after.setEnabled(explicit)
        self.source.setEnabled(not explicit)

    def _reset(self):
        for box in (self.before, self.after):
            for b in (box.dx, box.dy, box.tx, box.ty, box.tz):
                b.setValue(0.0)
            box.order.setCurrentIndex(0)
        self.mode.setCurrentIndex(0)

    def aperture(self):
        """Flächenapertur aus dem Reiter „Apertur“ (oder None)."""
        return self.aperture_box.value()

    def special_values(self) -> dict:
        """Gitter- bzw. ABCD-Parameter ``{Spalte: Wert}`` (sonst leer)."""
        return {} if self.special_box is None else self.special_box.values()

    def tilt(self) -> SurfaceTilt | None:
        mode = self.mode.currentData()
        t = SurfaceTilt(self.before.value(),
                        self.after.value() if mode == "EXPLICIT"
                        else TiltDecenter(), mode,
                        None if mode == "EXPLICIT"
                        else self.source.currentData())
        return None if t.is_zero else t


def _row_combo(doc: LensDocument, current: int | None = None,
               only=None) -> QComboBox:
    c = QComboBox()
    for j in range(1, len(doc.rows) - 1):
        r = doc.rows[j]
        if only is not None and not only(r):
            continue
        c.addItem(f"{doc.label(j)}  {r.comment}", r.id)
        if current == j:
            c.setCurrentIndex(c.count() - 1)
    return c


def _buttons(dlg, lay):
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addRow(bb)


class FoldMirrorDialog(QDialog):
    """Werkzeug „Faltspiegel einfügen“."""

    def __init__(self, doc: LensDocument, current: int | None = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Faltspiegel einfügen"))
        form = QFormLayout(self)
        hint = QLabel(tr("Die Fläche muss eine plane Hilfsfläche in Luft an "
                         "der Faltstelle sein (vorher mit Einfg anlegen). "
                         "Sie wird Spiegel zwischen zwei Coordinate Breaks; "
                         "alle folgenden Radien und Dicken wechseln das "
                         "Vorzeichen."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        form.addRow(hint)
        self.row = _row_combo(doc, current, lambda r: (
            r.kind == "STANDARD" and not r.glass.value
            and not r.is_stop))
        self.angle = _spin(-179.0, 179.0, 90.0, 3, " °")
        self.axis = QComboBox()
        self.axis.addItem(tr("um x (Faltung in y-z)"), "X")
        self.axis.addItem(tr("um y (Faltung in x-z)"), "Y")
        form.addRow(tr("Fläche:"), self.row)
        form.addRow(tr("Ablenkwinkel:"), self.angle)
        form.addRow(tr("Kippachse:"), self.axis)
        _buttons(self, form)

    def values(self):
        return (self.row.currentData(), self.angle.value(),
                self.axis.currentData())


class TiltElementsDialog(QDialog):
    """Werkzeug „Flächen verkippen/dezentrieren“."""

    def __init__(self, doc: LensDocument, current: int | None = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Flächen verkippen/dezentrieren"))
        form = QFormLayout(self)
        hint = QLabel(tr("Vor die Gruppe kommt ein Coordinate Break mit den "
                         "Werten, dahinter eine Hilfsfläche zurück zum "
                         "Scheitel und ein Coordinate Break mit Pickups "
                         "(Faktor −1), der das alte Koordinatensystem "
                         "herstellt."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        form.addRow(hint)
        self.first = _row_combo(doc, current)
        self.last = _row_combo(doc, current)
        form.addRow(tr("Erste Fläche:"), self.first)
        form.addRow(tr("Letzte Fläche:"), self.last)
        self.td = TiltDecenterBox(tr("Verkippen/Dezentrieren"))
        form.addRow(self.td)
        _buttons(self, form)

    def values(self):
        td = self.td.value()
        return (self.first.currentData(), self.last.currentData(), td)


class ReverseDialog(QDialog):
    """Werkzeug „Flächen umkehren“."""

    def __init__(self, doc: LensDocument, current: int | None = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Flächen umkehren"))
        form = QFormLayout(self)
        hint = QLabel(tr("Kehrt die Reihenfolge um: Radien wechseln das "
                         "Vorzeichen, Gläser und Dicken wandern mit. "
                         "Lösungen der Gruppe werden entfernt."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        form.addRow(hint)
        self.first = _row_combo(doc, current)
        self.last = _row_combo(doc, current)
        form.addRow(tr("Erste Fläche:"), self.first)
        form.addRow(tr("Letzte Fläche:"), self.last)
        _buttons(self, form)

    def values(self):
        return self.first.currentData(), self.last.currentData()


__all__ = ["FoldMirrorDialog", "ReverseDialog", "SurfaceDialog",
           "TiltDecenterBox", "TiltElementsDialog"]
