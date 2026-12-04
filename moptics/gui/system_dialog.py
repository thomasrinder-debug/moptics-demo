"""Dialog Systemdaten: Apertur, Felder (nur y), Wellenlängen, Sonstiges.

„Übernehmen“ schreibt alle Änderungen als einen Rückgängig-Schritt in das
Dokument (``LensDocument.set_system``).
"""

from __future__ import annotations

from PySide6.QtCore import QT_TRANSLATE_NOOP, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from ..design import i18n as dt
from ..design.document import WL_C, WL_D, WL_F, LensDocument
from .i18n import tr

# Texte werden bei der Anzeige mit tr() übersetzt
APERTURES = [
    ("EPD", QT_TRANSLATE_NOOP(
        "", "Durchmesser der Eintrittspupille (Entrance Pupil Diameter)"),
     "mm"),
    ("FLOAT", QT_TRANSLATE_NOOP(
        "", "Blende bestimmt die Öffnung (Float By Stop Size)"), ""),
    ("FNUM", QT_TRANSLATE_NOOP(
        "", "Blendenzahl bildseitig, für ∞ (Image Space F/#)"), ""),
    ("NA", QT_TRANSLATE_NOOP(
        "", "Numerische Apertur objektseitig (Object Space NA)"), ""),
]
PRESETS = {
    QT_TRANSLATE_NOOP("", "F, d, C (sichtbar)"):
        [(WL_F, 1.0), (WL_D, 1.0), (WL_C, 1.0)],
    "F′, e, C′": [(0.4799914, 1.0), (0.5460740, 1.0), (0.6438469, 1.0)],
    QT_TRANSLATE_NOOP("", "nur d"): [(WL_D, 1.0)],
    QT_TRANSLATE_NOOP("", "HeNe 632,8 nm"): [(0.6328, 1.0)],
}


def _num(text: str) -> float:
    return dt.parse_number(text)


def _table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _set_rows(t: QTableWidget, rows) -> None:
    t.setRowCount(0)
    for vals in rows:
        r = t.rowCount()
        t.insertRow(r)
        for c, v in enumerate(vals):
            t.setItem(r, c, QTableWidgetItem(dt.decimal(f"{v:g}")))


def _get_rows(t: QTableWidget):
    out = []
    for r in range(t.rowCount()):
        vals = []
        for c in range(t.columnCount()):
            it = t.item(r, c)
            vals.append(_num(it.text() if it else "0"))
        out.append(tuple(vals))
    return out


class SystemDialog(QDialog):
    """Nicht modaler Dialog; ``applied`` nach erfolgreichem Übernehmen,
    ``message`` mit Klartext bei Fehlern."""

    applied = Signal()
    message = Signal(str)

    def __init__(self, doc: LensDocument, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Systemdaten"))
        self.setModal(False)
        self.doc = doc
        tabs = QTabWidget()
        # Apertur
        w = QWidget()
        f = QFormLayout(w)
        self.ap_type = QComboBox()
        for key, text, _ in APERTURES:
            self.ap_type.addItem(tr(text), key)
        self.ap_value = QDoubleSpinBox()
        self.ap_value.setRange(0.0, 1e5)
        self.ap_value.setDecimals(4)
        f.addRow(tr("Aperturtyp:"), self.ap_type)
        f.addRow(tr("Wert:"), self.ap_value)
        hint = QLabel(tr("Bei „Blende bestimmt die Öffnung“ gilt der "
                         "Halbdurchmesser (U) der Blendenfläche."))
        hint.setWordWrap(True)
        f.addRow(hint)
        tabs.addTab(w, tr("Apertur"))
        # Felder
        w = QWidget()
        v = QVBoxLayout(w)
        h = QHBoxLayout()
        self.field_type = QComboBox()
        self.field_type.addItem(
            tr("Feldwinkel in Grad (Objekt im Unendlichen)"), "ANGLE")
        self.field_type.addItem(tr("Objekthöhe in mm (endliches Objekt)"),
                                "HEIGHT")
        h.addWidget(QLabel(tr("Feldtyp:")))
        h.addWidget(self.field_type, 1)
        v.addLayout(h)
        self.fields = _table(["y", tr("Gewicht")])
        v.addWidget(self.fields)
        v.addLayout(self._row_buttons(self.fields, (0.0, 1.0), 12))
        v.addWidget(QLabel(tr("Fassung 1 kennt nur Felder in y-Richtung.")))
        tabs.addTab(w, tr("Felder"))
        # Wellenlängen
        w = QWidget()
        v = QVBoxLayout(w)
        self.wls = _table(["λ / µm", tr("Gewicht")])
        v.addWidget(self.wls)
        v.addLayout(self._row_buttons(self.wls, (WL_D, 1.0), 12))
        h = QHBoxLayout()
        self.primary = QComboBox()
        h.addWidget(QLabel(tr("Hauptwellenlänge (Nr.):")))
        h.addWidget(self.primary)
        self.preset = QComboBox()
        self.preset.addItem(tr("Vorlage …"))
        for k in PRESETS:
            self.preset.addItem(tr(k), k)
        self.preset.activated.connect(self._apply_preset)
        h.addWidget(self.preset)
        v.addLayout(h)
        self.wls.itemChanged.connect(self._refresh_primary)
        tabs.addTab(w, tr("Wellenlängen"))
        # Sonstiges
        w = QWidget()
        f = QFormLayout(w)
        self.aiming = QComboBox()
        self.aiming.addItem(tr("aus: Start über die paraxiale "
                               "Eintrittspupille (Ray Aiming Off)"), "OFF")
        self.aiming.addItem(tr("Hauptstrahl auf die Blendenmitte (Ray Aiming "
                               "Real)"), "CHIEF")
        self.afocal = QCheckBox(tr("Afokaler Bildraum (Bildfehler als "
                                   "Winkel)"))
        self.obj_ref = QDoubleSpinBox()
        self.obj_ref.setRange(0.001, 1e5)
        self.obj_ref.setDecimals(3)
        self.sd_margin = QDoubleSpinBox()
        self.sd_margin.setRange(0.0, 1e3)
        self.sd_margin.setDecimals(3)
        self.catalogs = QLineEdit()
        f.addRow(tr("Strahlzielung:"), self.aiming)
        f.addRow(self.afocal)
        f.addRow(tr("Bezugsebene vor Fläche 1 bei Objekt ∞ / mm:"),
                 self.obj_ref)
        f.addRow(tr("Zuschlag auf automatische Halbdurchmesser / mm:"),
                 self.sd_margin)
        f.addRow(tr("Glaskataloge (Reihenfolge, mit Komma):"), self.catalogs)
        tabs.addTab(w, tr("Sonstiges"))

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Apply
                              | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Apply).setText(tr("Übernehmen"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Schließen"))
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.Apply).clicked.connect(self.apply)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(bb)
        self.tabs = tabs
        self.load()

    def _row_buttons(self, table, default, maximum):
        h = QHBoxLayout()
        add = QPushButton(tr("Zeile hinzufügen"))
        rem = QPushButton(tr("Zeile entfernen"))

        def do_add():
            if table.rowCount() < maximum:
                rows = _get_rows(table) + [default]
                _set_rows(table, rows)
                self._refresh_primary()

        def do_rem():
            r = table.currentRow()
            if table.rowCount() > 1:
                table.removeRow(r if r >= 0 else table.rowCount() - 1)
                self._refresh_primary()
        add.clicked.connect(do_add)
        rem.clicked.connect(do_rem)
        h.addWidget(add)
        h.addWidget(rem)
        h.addStretch(1)
        return h

    def _refresh_primary(self, *_):
        cur = max(self.primary.currentIndex(), 0)
        self.primary.blockSignals(True)
        self.primary.clear()
        for r in range(self.wls.rowCount()):
            it = self.wls.item(r, 0)
            self.primary.addItem(f"{r + 1}: {it.text() if it else ''} µm")
        self.primary.setCurrentIndex(min(cur, self.primary.count() - 1))
        self.primary.blockSignals(False)

    def _apply_preset(self, i: int) -> None:
        if i <= 0:
            return
        rows = PRESETS[self.preset.itemData(i)]
        _set_rows(self.wls, rows)
        self._refresh_primary()
        self.primary.setCurrentIndex(len(rows) // 2)
        self.preset.setCurrentIndex(0)

    def set_document(self, doc: LensDocument) -> None:
        self.doc = doc
        self.load()

    def load(self) -> None:
        sd = self.doc.system
        self.ap_type.setCurrentIndex(
            [a[0] for a in APERTURES].index(sd.aperture_type))
        self.ap_value.setValue(sd.aperture_value)
        self.field_type.setCurrentIndex(0 if sd.field_type == "ANGLE" else 1)
        _set_rows(self.fields, sd.fields)
        self.wls.blockSignals(True)
        _set_rows(self.wls, sd.wavelengths)
        self.wls.blockSignals(False)
        self._refresh_primary()
        self.primary.setCurrentIndex(sd.primary)
        self.aiming.setCurrentIndex(0 if sd.ray_aiming == "OFF" else 1)
        self.afocal.setChecked(sd.afocal)
        self.obj_ref.setValue(sd.object_reference)
        self.sd_margin.setValue(sd.sd_margin)
        self.catalogs.setText(", ".join(sd.catalogs))

    def values(self) -> dict:
        return dict(
            aperture_type=self.ap_type.currentData(),
            aperture_value=self.ap_value.value(),
            field_type=self.field_type.currentData(),
            fields=_get_rows(self.fields),
            wavelengths=_get_rows(self.wls),
            primary=max(self.primary.currentIndex(), 0),
            ray_aiming=self.aiming.currentData(),
            afocal=self.afocal.isChecked(),
            object_reference=self.obj_ref.value(),
            sd_margin=self.sd_margin.value(),
            catalogs=[c.strip() for c in self.catalogs.text().split(",")
                      if c.strip()] or ["SCHOTT"],
        )

    def apply(self) -> bool:
        try:
            vals = self.values()
            changes = {k: v for k, v in vals.items()
                       if getattr(self.doc.system, k) != v}
            if changes:
                self.doc.set_system(**changes)
                self.applied.emit()
        except (ValueError, KeyError) as e:
            self.message.emit(tr("Systemdaten: {fehler}").format(fehler=e))
            return False
        return True

    def _ok(self) -> None:
        if self.apply():
            self.accept()


__all__ = ["SystemDialog"]
