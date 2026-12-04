"""Linsendaten-Editor: Tabelle über dem :class:`LensDocument`.

Jede Eingabe wird ein Befehl des Dokuments (Rückgängig im Modell). Werte
aus Lösungen und automatische Halbdurchmesser kommen aus dem letzten
Rechenergebnis und erscheinen grau und kursiv; Zellen mit Fehlern rot.
"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    QT_TRANSLATE_NOOP, QAbstractTableModel, QModelIndex, Qt, Signal,
)
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QHeaderView, QMenu, QTableView,
)

from ..design import i18n as dt
from ..design.document import (
    ABCD_COLUMNS, CB_COLUMNS, GRATING_COLUMNS, MIRROR, EdgeThickness, FNumber, LensDocument, MarginalHeight,
    Pickup, Variable,
)
from . import surface_params as sp
from .i18n import tr

# (Überschrift, Spalte im Dokument, Tooltip); übersetzt wird bei der Anzeige
COLUMNS = [
    (QT_TRANSLATE_NOOP("", "Typ"), "kind", QT_TRANSLATE_NOOP(
        "", "STANDARD: Kugel/Kegelschnitt; PARAXIAL: dünne Linse; "
        "Coord. Break: Koordinatentransformation ohne Fläche; Diffraction "
        "Grating: Beugungsgitter; ABCD: Matrix als Black Box (Zemax Surface "
        "Type). „T“: Fläche hat Tilt/Decenter, „A“: Fläche hat eine "
        "Flächenapertur (Flächeneigenschaften).")),
    (QT_TRANSLATE_NOOP("", "Kommentar"), "comment",
     QT_TRANSLATE_NOOP("", "freier Text")),
    ("Radius / f′", "radius", QT_TRANSLATE_NOOP(
        "", "Radius in mm, + Krümmungsmittelpunkt rechts "
        "(in Lichtrichtung), ∞ = eben. Bei PARAXIAL die Brennweite f′. "
        "(Zemax Radius)")),
    (QT_TRANSLATE_NOOP("", "Dicke"), "thickness", QT_TRANSLATE_NOOP(
        "", "Abstand zum Scheitel der nächsten Fläche in mm, "
        "+ in Lichtrichtung; bei OBJ ∞ = Objekt im Unendlichen. "
        "(Zemax Thickness)")),
    (QT_TRANSLATE_NOOP("", "Glas"), "glass", QT_TRANSLATE_NOOP(
        "", "Glasname aus den Katalogen, leer = Luft, MIRROR = "
        "Spiegel (Dicken dahinter negativ) (Zemax Material)")),
    (QT_TRANSLATE_NOOP("", "Halbdurchm."), "semi_diameter", QT_TRANSLATE_NOOP(
        "", "Halbdurchmesser in mm; leer = "
        "automatisch aus den Strahlen, sonst U (Zemax Semi-Diameter)")),
    (QT_TRANSLATE_NOOP("", "Konik"), "conic", QT_TRANSLATE_NOOP(
        "", "Konische Konstante K (0 = Kugel, −1 = Paraboloid) "
        "(Zemax Conic)")),
    (QT_TRANSLATE_NOOP("", "Dez. X"), "decenter_x", QT_TRANSLATE_NOOP(
        "", "Coordinate Break: Verschiebung in x / mm (Zemax Par 1)")),
    (QT_TRANSLATE_NOOP("", "Dez. Y"), "decenter_y", QT_TRANSLATE_NOOP(
        "", "Coordinate Break: Verschiebung in y / mm (Zemax Par 2)")),
    ("Tilt X", "tilt_x", QT_TRANSLATE_NOOP(
        "", "Coordinate Break: Drehung um x / Grad, "
        "rechtshändig (Zemax Par 3)")),
    ("Tilt Y", "tilt_y", QT_TRANSLATE_NOOP(
        "", "Coordinate Break: Drehung um y / Grad (Zemax Par 4)")),
    ("Tilt Z", "tilt_z", QT_TRANSLATE_NOOP(
        "", "Coordinate Break: Drehung um z / Grad (Zemax Par 5)")),
    ("Order", "order", QT_TRANSLATE_NOOP(
        "", "Coordinate Break: 0 = erst Decenter, dann Tilt x, "
        "y, z; 1 = erst Tilt z, y, x, dann Decenter (Zemax Par 6)")),
    ("Par 7", "par7", sp.TIP["par7"]),
    ("Par 8", "par8", sp.TIP["par8"]),
]
SOLVE_COLUMNS = ("radius", "thickness", "conic", "glass", *CB_COLUMNS,
                 *GRATING_COLUMNS, *ABCD_COLUMNS)
VARIABLE_COLUMNS = ("radius", "focal_length", "thickness", "conic",
                    *CB_COLUMNS, *GRATING_COLUMNS, *ABCD_COLUMNS)
KIND_TEXT = {"STANDARD": "Standard", "PARAXIAL": "Paraxial",
             "COORDBRK": "Coord. Break", **sp.KIND_TEXT}


def inactive(row, key: str, i: int, last: int) -> bool:
    """Zelle ohne Bedeutung in dieser Zeile (leer, nicht editierbar)."""
    cb = row.kind == "COORDBRK"
    own = sp.inactive(row, key, i, last)       # Gitter, ABCD, Par 7/8
    if own is not None:
        return own
    if key in CB_COLUMNS or key == "order":
        return not cb
    if key in ("radius", "focal_length", "conic", "glass"):
        return i in (0, last) or cb
    if key == "semi_diameter":
        return cb
    if key == "thickness":
        return i == last
    return False


def is_demo_message(m) -> bool:
    """Meldung zur Grenze der Demo (``demo.*`` im Katalog)?"""
    return str(getattr(m, "key", "")).startswith("demo.")


def fmt_value(v) -> str:
    if isinstance(v, str):
        return v
    if v is None:
        return ""
    if math.isinf(v):
        return "∞" if v > 0 else "−∞"
    return dt.decimal(f"{v:.10g}")


class LensTableModel(QAbstractTableModel):
    """Tabellenmodell; ``changed`` nach jedem erfolgreichen Befehl,
    ``message`` mit Klartext bei abgelehnten Eingaben."""

    changed = Signal()
    message = Signal(str)
    # Grenze der Demo (Flächenzahl, nur lesen): Hinweis im Fenster
    notice = Signal(str)

    def __init__(self, doc: LensDocument, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.result = None
        self.header_kind = None    # Art der gewählten Zeile (Spaltenköpfe)

    def set_header_kind(self, kind) -> None:
        """Spaltenköpfe Par 1 … 8 nach der gewählten Zeile (wie Zemax)."""
        if kind != self.header_kind:
            self.header_kind = kind
            self.headerDataChanged.emit(Qt.Horizontal, 0, len(COLUMNS) - 1)

    # --- Anbindung -------------------------------------------------------
    def set_document(self, doc: LensDocument) -> None:
        self.beginResetModel()
        self.doc = doc
        self.result = None
        self.endResetModel()

    def refresh(self) -> None:
        self.beginResetModel()
        self.endResetModel()

    def set_result(self, result) -> None:
        self.result = result
        top = self.index(0, 0)
        bottom = self.index(self.rowCount() - 1, self.columnCount() - 1)
        self.dataChanged.emit(top, bottom)

    def column_key(self, index: QModelIndex) -> str:
        key = COLUMNS[index.column()][1]
        kind = self.doc.rows[index.row()].kind
        if key == "radius" and kind == "PARAXIAL":
            return "focal_length"
        return sp.param_key(kind, key)          # Par-Spalten Gitter/ABCD

    # --- Qt-Modell -------------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.doc.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            if orientation == Qt.Horizontal:
                own = sp.header(self.header_kind, COLUMNS[section][1])
                return own or tr(COLUMNS[section][0])
            if section < len(self.doc.rows):
                return self.doc.label(section)
        if role == Qt.ToolTipRole and orientation == Qt.Horizontal:
            return tr(COLUMNS[section][2])
        return None

    def flags(self, index):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        key = self.column_key(index)
        i = index.row()
        last = len(self.doc.rows) - 1
        if key == "kind" or getattr(self.doc, "read_only", False):
            return f
        if inactive(self.doc.rows[i], key, i, last):
            return f
        return f | Qt.ItemIsEditable

    def _resolved(self, row_id: str, key: str):
        r = self.result
        if r is None or r.model is None:
            return None
        return r.model.resolved.values.get(row_id, {}).get(key)

    def _auto_sd(self, i: int):
        r = self.result
        if r is None or r.layout is None or i >= len(r.layout.surfaces):
            return None
        if r.revision != self.doc.revision and len(r.layout.surfaces) != len(
                self.doc.rows):
            return None
        return r.layout.surfaces[i].sd

    def _issue(self, row_id: str, key: str):
        r = self.result
        if r is None:
            return None
        for iss in r.issues:
            if iss.row_id == row_id and (iss.column == key or (
                    iss.column is None)):
                return iss
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.doc.rows[index.row()]
        key = self.column_key(index)
        i = index.row()
        last = len(self.doc.rows) - 1
        if key == "kind":
            if role == Qt.DisplayRole:
                if i in (0, last):
                    return ""
                return KIND_TEXT.get(row.kind, row.kind) + (
                    "  T" if row.tilt is not None else "") + (
                    "  A" if row.aperture is not None else "")
            if role == Qt.ForegroundRole and row.kind == "COORDBRK":
                return QBrush(QColor("#1060a0"))
            return None
        if key == "order":
            if role in (Qt.DisplayRole, Qt.EditRole):
                return "" if row.kind != "COORDBRK" else str(row.order)
            if role == Qt.ToolTipRole:
                return tr(COLUMNS[index.column()][2])
            return None
        if row.kind == "COORDBRK" and key == "glass":
            return "–" if role == Qt.DisplayRole else None
        if key in ("par7", "par8"):                 # nur bei ABCD belegt
            return tr(COLUMNS[index.column()][2]) if (
                role == Qt.ToolTipRole) else None
        if key == "comment":
            if role in (Qt.DisplayRole, Qt.EditRole):
                return row.comment
            return None
        if key == "semi_diameter":
            if row.kind == "COORDBRK":
                return None
            user = row.semi_diameter
            if role == Qt.EditRole:
                return "" if user is None else fmt_value(user)
            if role == Qt.DisplayRole:
                if user is not None:
                    return f"{fmt_value(user)}  U"
                auto = self._auto_sd(i)
                return "" if auto is None else dt.decimal(f"{auto:.4f}")
            if role == Qt.ForegroundRole and user is None:
                return QBrush(QColor("gray"))
            if role == Qt.ToolTipRole:
                return tr(COLUMNS[index.column()][2])
            return None
        cell = row.cell(key)
        solve = cell.solve
        hidden = inactive(row, key, i, last)
        if role == Qt.DisplayRole:
            if hidden:
                return ""
            v = cell.value
            if solve is not None and not isinstance(solve, Variable):
                rv = self._resolved(row.id, key)
                if rv is not None:
                    v = rv
            text = fmt_value(v)
            return f"{text}  {solve.code}" if solve is not None else text
        if role == Qt.EditRole:
            return fmt_value(cell.value)
        if role == Qt.ForegroundRole and key == "glass" and \
                cell.value == MIRROR:
            return QBrush(QColor("#1060a0"))
        if role == Qt.FontRole and solve is not None and not isinstance(
                solve, Variable):
            f = QFont()
            f.setItalic(True)
            return f
        if role == Qt.ForegroundRole and solve is not None and not isinstance(
                solve, Variable):
            return QBrush(QColor("#606060"))
        if role == Qt.BackgroundRole and self._issue(row.id, key):
            return QBrush(QColor("#ffd0d0"))
        if role == Qt.ToolTipRole:
            iss = self._issue(row.id, key)
            tip = tr(COLUMNS[index.column()][2])
            if key == "focal_length":
                tip = tr("Brennweite f′ der dünnen Linse in mm")
            tip = sp.tip(key) or tip
            if solve is not None:
                tip += "\n" + tr("Lösung: {loesung}").format(
                    loesung=_solve_text(solve, self.doc))
            if iss is not None:
                tip += f"\n{dt.level_text(iss.level)}: {dt.render(iss.text)}"
            return tip
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole or not index.isValid():
            return False
        key = self.column_key(index)
        rid = self.doc.rows[index.row()].id
        try:
            if key == "comment":
                self.doc.set_comment(rid, value)
            elif key == "semi_diameter":
                text = str(value).strip()
                self.doc.set_semi_diameter(rid, None if text == "" else text)
            elif key == "order":
                text = str(value).strip()
                if text not in ("0", "1"):
                    raise ValueError(tr("Order ist 0 (Decenter, dann Tilt) "
                                        "oder 1 (Tilt, dann Decenter)."))
                self.doc.set_order(rid, int(text))
            else:
                self.doc.set_value(rid, key, value)
        except (ValueError, KeyError) as e:
            self.message.emit(str(e.args[0] if e.args else e))
            return False
        self.dataChanged.emit(index, index)
        self.changed.emit()
        return True


def _n(v) -> str:
    return dt.num(v, 10)


def _solve_text(s, doc) -> str:
    if isinstance(s, Variable):
        return tr("Variable (V)")
    if isinstance(s, MarginalHeight):
        return tr("Randstrahlhöhe {h} mm (M)").format(h=_n(s.height))
    if isinstance(s, Pickup):
        try:
            src = doc.label(s.source)
        except KeyError:
            src = tr("{quelle} (gelöscht)").format(quelle=s.source)
        return tr("Übernahme von Fläche {quelle}, Faktor {faktor}, "
                  "Versatz {versatz} (P)").format(
            quelle=src, faktor=_n(s.scale), versatz=_n(s.offset))
    if isinstance(s, FNumber):
        return tr("Blendenzahl {k} hinter der Fläche (F)").format(
            k=_n(s.value))
    if isinstance(s, EdgeThickness):
        if s.height:
            return tr("Randdicke {d} mm in {h} mm Höhe (E)").format(
                d=_n(s.value), h=_n(s.height))
        return tr("Randdicke {d} mm (E)").format(d=_n(s.value))
    return f"{type(s).__name__} ({s.code})"


class LensTable(QTableView):
    """Tabellenansicht mit Kontextmenü, F8 (Variable), Einfg/Entf."""

    row_selected = Signal(int)

    def __init__(self, model: LensTableModel, parent=None):
        super().__init__(parent)
        self.setModel(model)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.DoubleClicked
                             | QAbstractItemView.EditKeyPressed
                             | QAbstractItemView.AnyKeyPressed)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.horizontalHeader().setStretchLastSection(True)
        self.setAlternatingRowColors(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        for col, w in enumerate((90, 120, 130, 130, 90, 110, 70, 70, 70,
                                 70, 70, 70, 50, 70, 70)):
            self.setColumnWidth(col, w)
        a = QAction(tr("Variable an/aus"), self)
        a.setShortcut(QKeySequence(Qt.Key_F8))
        a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        a.triggered.connect(self.toggle_variable)
        self.addAction(a)
        self.action_variable = a

    @property
    def lens_model(self) -> LensTableModel:
        return self.model()

    @property
    def doc(self) -> LensDocument:
        return self.model().doc

    def currentChanged(self, current, previous):
        super().currentChanged(current, previous)
        if current.isValid():
            self.lens_model.set_header_kind(
                self.doc.rows[current.row()].kind)
            self.row_selected.emit(current.row())

    def _run(self, fn, *args) -> bool:
        try:
            fn(*args)
        except (ValueError, KeyError, IndexError) as e:
            m = e.args[0] if e.args else e
            if is_demo_message(m):
                self.lens_model.notice.emit(str(m))
            else:
                self.lens_model.message.emit(str(m))
            return False
        self.lens_model.refresh()
        self.lens_model.changed.emit()
        return True

    # --- Befehle -----------------------------------------------------------
    def toggle_variable(self) -> None:
        idx = self.currentIndex()
        if not idx.isValid():
            return
        key = self.lens_model.column_key(idx)
        row = self.doc.rows[idx.row()]
        if key not in VARIABLE_COLUMNS or inactive(
                row, key, idx.row(), len(self.doc.rows) - 1):
            self.lens_model.message.emit(
                tr("Variable nur bei Radius, Brennweite, Dicke, Konik und "
                   "den Parametern eines Coordinate Break."))
            return
        rid = row.id
        self._run(self.doc.toggle_variable, rid, key)
        self.setCurrentIndex(idx)

    def insert_row(self, after: bool = False) -> None:
        idx = self.currentIndex()
        i = idx.row() if idx.isValid() else len(self.doc.rows) - 1
        i = i + 1 if after else i
        i = min(max(i, 1), len(self.doc.rows) - 1)
        self._run(self.doc.insert_row, i)
        self.setCurrentIndex(self.model().index(i, 2))

    def delete_row(self) -> None:
        idx = self.currentIndex()
        if idx.isValid():
            rid = self.doc.rows[idx.row()].id
            refs = self.doc.references_to(rid)
            if refs:
                self.lens_model.message.emit(
                    tr("Achtung: {n} Pickup(s) zeigten auf diese "
                       "Fläche; sie melden jetzt einen Fehler.").format(
                        n=len(refs)))
            self._run(self.doc.delete_row, rid)

    def keyPressEvent(self, event):
        if self.state() != QAbstractItemView.EditingState:
            if event.key() == Qt.Key_Insert:
                self.insert_row(bool(event.modifiers() & Qt.ControlModifier))
                return
            if event.key() == Qt.Key_Delete:
                idx = self.currentIndex()
                key = self.lens_model.column_key(idx) if idx.isValid() else ""
                if key == "semi_diameter":
                    rid = self.doc.rows[idx.row()].id
                    self._run(self.doc.set_semi_diameter, rid, None)
                else:
                    self.delete_row()
                return
        super().keyPressEvent(event)

    # --- Kontextmenü -------------------------------------------------------
    def _menu(self, pos) -> None:
        idx = self.indexAt(pos)
        if idx.isValid():
            self.setCurrentIndex(idx)
        menu = QMenu(self)
        doc = self.doc
        if idx.isValid():
            i = idx.row()
            row = doc.rows[i]
            key = self.lens_model.column_key(idx)
            last = len(doc.rows) - 1
            if key in ("focal_length", *SOLVE_COLUMNS) and not inactive(
                    row, key, i, last) and not (i == 0 and key != "thickness"):
                sm = menu.addMenu(tr("Lösung"))
                sm.addAction(tr("Keine"), lambda: self._run(
                    doc.set_solve, row.id, key, None))
                if key != "glass":
                    sm.addAction(tr("Variable (V)") + "\tF8",
                                 self.toggle_variable)
                if key == "thickness" and 0 < i < last:
                    sm.addAction(tr("Randstrahlhöhe (M) …"),
                                 lambda: self._marginal(row.id))
                    sm.addAction(tr("Randdicke (E) …"),
                                 lambda: self._edge(row.id))
                if key == "radius" and 0 < i < last and not row.is_mirror:
                    sm.addAction(tr("Blendenzahl (F) …"),
                                 lambda: self._fnumber(row.id))
                if i > 1:
                    sm.addAction(tr("Übernahme von früherer Fläche (P) …"),
                                 lambda: self._pickup(row.id, key, i))
            if key == "semi_diameter":
                menu.addAction(tr("Halbdurchmesser automatisch"),
                               lambda: self._run(doc.set_semi_diameter,
                                                 row.id, None))
            if 0 < i < last:
                menu.addAction(tr("Als Blende (STO) setzen"),
                               lambda: self._run(doc.set_stop, row.id))
                tm = menu.addMenu(tr("Flächentyp"))
                tm.addAction("Standard", lambda: self._run(
                    doc.set_kind, row.id, "STANDARD"))
                tm.addAction(tr("Paraxial (dünne Linse)"), lambda: self._run(
                    doc.set_kind, row.id, "PARAXIAL"))
                tm.addAction("Coordinate Break", lambda: self._run(
                    doc.set_kind, row.id, "COORDBRK"))
                tm.addAction(tr("Diffraction Grating (Beugungsgitter)"),
                             lambda: self._run(doc.set_kind, row.id,
                                               "GRATING"))
                tm.addAction(tr("ABCD (Matrix)"), lambda: self._run(
                    doc.set_kind, row.id, "ABCD"))
                if row.kind in ("STANDARD", "GRATING"):
                    if row.is_mirror:
                        menu.addAction(tr("Spiegel aufheben (Luft)"),
                                       lambda: self._run(doc.set_value,
                                                         row.id, "glass", ""))
                    else:
                        menu.addAction(tr("Als Spiegel (MIRROR)"),
                                       lambda: self._run(doc.set_value,
                                                         row.id, "glass",
                                                         MIRROR))
                if row.kind != "COORDBRK":
                    menu.addAction(tr("Flächeneigenschaften: Tilt/Decenter …"),
                                   lambda: self.surface_properties(row.id))
            menu.addSeparator()
        menu.addAction(tr("Zeile einfügen davor") + "\t" + tr("Einfg"),
                       self.insert_row)
        menu.addAction(tr("Zeile einfügen danach") + "\t" + tr("Strg+Einfg"),
                       lambda: self.insert_row(True))
        menu.addAction(tr("Zeile löschen") + "\t" + tr("Entf"),
                       self.delete_row)
        menu.exec(self.viewport().mapToGlobal(pos))

    def surface_properties(self, row_id: str | None = None) -> None:
        """Flächendialog mit Reiter Tilt/Decenter (wie Zemax Surface
        Properties)."""
        from .geometry_dialogs import SurfaceDialog
        if row_id is None:
            idx = self.currentIndex()
            if not idx.isValid():
                return
            row_id = self.doc.rows[idx.row()].id
        dlg = SurfaceDialog(self.doc, row_id, self)
        if dlg.exec() == QDialog.Accepted:
            row = self.doc.row(row_id)
            from ..design.abcd import set_surface_params
            self._run(set_surface_params, self.doc, row_id,
                      dlg.special_values())
            if dlg.tilt() != row.tilt:
                self._run(self.doc.set_tilt, row_id, dlg.tilt())
            try:
                ap = dlg.aperture()
            except ValueError as e:
                self.lens_model.message.emit(str(e.args[0] if e.args
                                                 else e))
                return
            if ap != row.aperture:
                self._run(self.doc.set_aperture, row_id, ap)

    def _marginal(self, row_id: str) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Lösung M: Randstrahlhöhe"))
        form = QFormLayout(dlg)
        h = QDoubleSpinBox()
        h.setRange(-1e4, 1e4)
        h.setDecimals(4)
        cur = self.doc.row(row_id).thickness.solve
        h.setValue(cur.height if isinstance(cur, MarginalHeight) else 0.0)
        form.addRow(tr("Höhe auf der nächsten Fläche / mm "
                       "(0 = paraxialer Fokus):"), h)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.Accepted:
            self._run(self.doc.set_solve, row_id, "thickness",
                      MarginalHeight(h.value()))

    def _value_dialog(self, title, fields):
        """Kleiner Dialog mit Zahlenfeldern [(Text, Wert, min, max)]."""
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        form = QFormLayout(dlg)
        boxes = []
        for text, val, lo, hi in fields:
            b = QDoubleSpinBox()
            b.setRange(lo, hi)
            b.setDecimals(4)
            b.setValue(val)
            form.addRow(text, b)
            boxes.append(b)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return None
        return [b.value() for b in boxes]

    def _fnumber(self, row_id: str) -> None:
        cur = self.doc.row(row_id).radius.solve
        v = self._value_dialog(tr("Lösung F: Blendenzahl"), [(
            tr("Blendenzahl hinter der Fläche (Randstrahl u′ = −1/(2k)):"),
            cur.value if isinstance(cur, FNumber) else 5.0, 0.1, 1e4)])
        if v:
            self._run(self.doc.set_solve, row_id, "radius", FNumber(v[0]))

    def _edge(self, row_id: str) -> None:
        cur = self.doc.row(row_id).thickness.solve
        ok = isinstance(cur, EdgeThickness)
        v = self._value_dialog(tr("Lösung E: Randdicke"), [
            (tr("Randdicke / mm:"), cur.value if ok else 1.0, -1e4, 1e4),
            (tr("in der Höhe / mm (0 = Halbdurchmesser U):"),
             cur.height if ok else 0.0, 0.0, 1e4)])
        if v:
            self._run(self.doc.set_solve, row_id, "thickness",
                      EdgeThickness(v[0], v[1]))

    def _pickup(self, row_id: str, key: str, i: int) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Lösung P: Übernahme"))
        form = QFormLayout(dlg)
        src = QComboBox()
        for j in range(1, i):
            r = self.doc.rows[j]
            src.addItem(f"{self.doc.label(j)}  {r.comment}", r.id)
        form.addRow(tr("von Fläche:"), src)
        scale = QDoubleSpinBox()
        scale.setRange(-1e3, 1e3)
        scale.setDecimals(6)
        scale.setValue(1.0)
        offset = QDoubleSpinBox()
        offset.setRange(-1e4, 1e4)
        offset.setDecimals(6)
        if key != "glass":
            radius = key == "radius"
            form.addRow(tr("Faktor: (auf die Krümmung 1/r)") if radius
                        else tr("Faktor:"), scale)
            form.addRow(tr("Versatz: in 1/mm") if radius
                        else tr("Versatz:"), offset)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if src.count() and dlg.exec() == QDialog.Accepted:
            self._run(self.doc.set_solve, row_id, key,
                      Pickup(src.currentData(), scale.value(), offset.value()))
