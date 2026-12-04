"""Werkzeug-Dialoge: Schieberegler, Optimieren (mit Hammer), Glaskarte."""

from __future__ import annotations

import math
import threading
import traceback

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QT_TRANSLATE_NOOP, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from ..design import extras
from ..design import i18n as dt
from ..design import optimize as opt
from ..design.document import NUMERIC_COLUMNS, Variable
from .i18n import tr
from .worker import snapshot

# übersetzt wird bei der Anzeige mit tr()
COLUMN_TEXT = {"radius": QT_TRANSLATE_NOOP("", "Radius"),
               "thickness": QT_TRANSLATE_NOOP("", "Dicke"),
               "conic": QT_TRANSLATE_NOOP("", "Konik"),
               "focal_length": QT_TRANSLATE_NOOP("", "Brennweite f′")}


def fmt(x, digits: int = 4) -> str:
    """Zahl mit fester Zahl von Nachkommastellen in der Schreibweise der
    Sprache; ∞ für unendlich, – für nicht berechnet."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    return dt.fixed(x, digits)


# ---------------------------------------------------------------------------
# Schieberegler (Zemax „Slider“)
# ---------------------------------------------------------------------------
class SliderDialog(QDialog):
    """Ein Zahlenwert des Editors am Schieberegler; die Analysen rechnen
    während der Bewegung mit. Eine Bewegung = ein Rückgängig-Schritt."""

    changed = Signal()
    message = Signal(str)
    STEPS = 1000

    def __init__(self, doc, row_id: str, column: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Schieberegler"))
        self.setModal(False)
        self.doc = doc
        self.row_id = row_id
        self.column = column
        r = doc.row(row_id)
        v = float(r.cell(column).value)
        if not math.isfinite(v):
            v = 1000.0 if column == "radius" else 0.0
        span = abs(v) * 0.5 if v else 10.0
        lay = QVBoxLayout(self)
        self.title = QLabel(
            tr("<b>{groesse}</b>, Fläche {flaeche}  {kommentar}").format(
                groesse=tr(COLUMN_TEXT.get(column, column)),
                flaeche=doc.label(row_id), kommentar=r.comment))
        lay.addWidget(self.title)
        form = QFormLayout()
        self.lo = QDoubleSpinBox()
        self.hi = QDoubleSpinBox()
        for b, val in ((self.lo, v - span), (self.hi, v + span)):
            b.setRange(-1e6, 1e6)
            b.setDecimals(4)
            b.setValue(val)
            b.valueChanged.connect(self._range_changed)
        h = QHBoxLayout()
        h.addWidget(self.lo)
        h.addWidget(QLabel(tr("bis")))
        h.addWidget(self.hi)
        form.addRow(tr("Bereich:"), h)
        lay.addLayout(form)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, self.STEPS)
        self.slider.setMinimumWidth(420)
        lay.addWidget(self.slider)
        self.value = QLabel()
        lay.addWidget(self.value)
        hint = QLabel(tr("Loslassen legt einen Rückgängig-Schritt an "
                         "(Strg+Z setzt den Wert zurück)."))
        hint.setStyleSheet("color: gray;")
        lay.addWidget(hint)
        self._live = False
        self._set_slider(v)
        self.slider.sliderPressed.connect(self._press)
        self.slider.sliderReleased.connect(self._release)
        self.slider.valueChanged.connect(self._moved)

    def _x(self, pos: int) -> float:
        lo, hi = self.lo.value(), self.hi.value()
        return lo + (hi - lo) * pos / self.STEPS

    def _set_slider(self, v: float) -> None:
        lo, hi = self.lo.value(), self.hi.value()
        pos = 0 if hi == lo else round((v - lo) / (hi - lo) * self.STEPS)
        self.slider.blockSignals(True)
        self.slider.setValue(max(0, min(self.STEPS, pos)))
        self.slider.blockSignals(False)
        self.value.setText(tr("Wert: {wert}").format(wert=fmt(v, 4)))

    def _range_changed(self, *_):
        v = float(self.doc.row(self.row_id).cell(self.column).value)
        self._set_slider(v)

    def _press(self) -> None:
        self.doc.begin_live()
        self._live = True

    def _release(self) -> None:
        self._live = False
        self.doc.end_live(tr("Schieberegler {groesse} {flaeche}").format(
            groesse=tr(COLUMN_TEXT[self.column]),
            flaeche=self.doc.label(self.row_id)))
        self.changed.emit()

    def _moved(self, pos: int) -> None:
        x = self._x(pos)
        if self.column == "radius" and abs(x) < 1e-9:
            return
        try:
            if self._live:
                self.doc.set_value_live(self.row_id, self.column, x)
            else:                       # Tastatur: je Schritt ein Befehl
                self.doc.set_value(self.row_id, self.column, x)
        except (ValueError, KeyError) as e:
            self.message.emit(str(e))
            return
        self.value.setText(tr("Wert: {wert}").format(wert=fmt(x, 4)))
        self.changed.emit()

    def closeEvent(self, event) -> None:
        if self._live:
            self._release()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Optimieren
# ---------------------------------------------------------------------------
class _OptSignals(QObject):
    progress = Signal(int, float)
    done = Signal(object, str)


class OptimizeDialog(QDialog):
    """Zielfunktion (RMS-Spot und Zielgrößen), lokale Optimierung und
    globale Suche (Hammer). Gerechnet wird auf einer Kopie im Hintergrund;
    das Ergebnis kommt als ein Rückgängig-Schritt ins Dokument."""

    applied = Signal()
    message = Signal(str)

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Optimieren"))
        self.setModal(False)
        self.doc = doc
        self.resize(720, 640)
        lay = QVBoxLayout(self)

        g = QGroupBox(tr("Variablen (Zellen mit F8 markiert); Grenzen leer = "
                         "frei"))
        v = QVBoxLayout(g)
        self.vars = QTableWidget(0, 5)
        self.vars.setHorizontalHeaderLabels(
            [tr("Fläche"), tr("Größe"), tr("Startwert"), tr("Untergrenze"),
             tr("Obergrenze")])
        self.vars.verticalHeader().setVisible(False)
        v.addWidget(self.vars)
        lay.addWidget(g, 2)

        g = QGroupBox(tr("Zielfunktion"))
        v = QVBoxLayout(g)
        form = QFormLayout()
        self.spot_weight = QDoubleSpinBox()
        self.spot_weight.setRange(0.0, 1e6)
        self.spot_weight.setDecimals(3)
        self.spot_weight.setValue(1.0)
        form.addRow(tr("Gewicht RMS-Spotradius (alle Felder, λ):"),
                    self.spot_weight)
        self.reference = QComboBox()
        self.reference.addItem(tr("Schwerpunkt"), "centroid")
        self.reference.addItem(tr("Hauptstrahl"), "chief")
        form.addRow(tr("Bezug des Spots:"), self.reference)
        self.rings = QSpinBox()
        self.rings.setRange(1, 12)
        self.rings.setValue(3)
        form.addRow(tr("Ringe der Pupillenabtastung:"), self.rings)
        v.addLayout(form)
        self.ops = QTableWidget(0, 5)
        self.ops.setHorizontalHeaderLabels(
            [tr("Zielgröße"), tr("Fläche"), tr("Ziel"), tr("Gewicht"),
             tr("Strahl Hx Hy Px Py")])
        self.ops.horizontalHeaderItem(4).setToolTip(tr(
            "Nur Strahloperanden: normiertes Feld und normierte Pupille, "
            "durch Leerzeichen getrennt, z. B. „0 1 0 1“"))
        self.ops.verticalHeader().setVisible(False)
        v.addWidget(self.ops)
        h = QHBoxLayout()
        b = QPushButton(tr("Zielgröße hinzufügen"))
        b.clicked.connect(lambda: self.add_operand())
        h.addWidget(b)
        b = QPushButton(tr("Zielgröße entfernen"))
        b.clicked.connect(self._remove_operand)
        h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        lay.addWidget(g, 2)

        h = QHBoxLayout()
        self.max_iter = QSpinBox()
        self.max_iter.setRange(1, 10000)
        self.max_iter.setValue(100)
        h.addWidget(QLabel(tr("Iterationen höchstens:")))
        h.addWidget(self.max_iter)
        self.starts = QSpinBox()
        self.starts.setRange(1, 1000)
        self.starts.setValue(16)
        h.addWidget(QLabel(tr("Starts (Hammer):")))
        h.addWidget(self.starts)
        h.addStretch(1)
        lay.addLayout(h)
        h = QHBoxLayout()
        self.btn_merit = QPushButton(tr("Zielfunktion berechnen"))
        self.btn_merit.clicked.connect(self.evaluate)
        self.btn_opt = QPushButton(tr("Optimieren"))
        self.btn_opt.clicked.connect(lambda: self.start(False))
        self.btn_hammer = QPushButton(tr("Hammer (global)"))
        self.btn_hammer.setToolTip(tr("Viele Starts in den Grenzen, Läufe "
                                      "parallel; ohne Grenzen werden "
                                      "Vorgaben genommen."))
        self.btn_hammer.clicked.connect(lambda: self.start(True))
        self.btn_stop = QPushButton(tr("Stopp"))
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop)
        self.auto_apply = QCheckBox(tr("Ergebnis übernehmen"))
        self.auto_apply.setChecked(True)
        for w in (self.btn_merit, self.btn_opt, self.btn_hammer,
                  self.btn_stop, self.auto_apply):
            h.addWidget(w)
        lay.addLayout(h)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        self._signals = _OptSignals()
        self._signals.progress.connect(self._progress)
        self._signals.done.connect(self._done)
        self._stop = threading.Event()
        self._thread = None
        self._start_revision = None
        self._hammer = False
        self.last = None
        self.refresh()

    # --- Tabellen --------------------------------------------------------
    def set_document(self, doc) -> None:
        self.doc = doc
        self.refresh()

    def refresh(self) -> None:
        """Variablen aus dem Dokument lesen (Grenzen bleiben, wenn die
        Variable bleibt)."""
        old = {}
        for r in range(self.vars.rowCount()):
            key = self.vars.item(r, 0).data(Qt.UserRole)
            old[key] = (self._cell(self.vars, r, 3), self._cell(self.vars,
                                                              r, 4))
        try:
            self._vars = opt.variables(self.doc)
        except Exception as e:  # noqa: BLE001
            self._vars = []
            self.status.setText(tr("Variablen: {fehler}").format(fehler=e))
        self.vars.setRowCount(0)
        for v in self._vars:
            r = self.vars.rowCount()
            self.vars.insertRow(r)
            it = QTableWidgetItem(self.doc.label(v.row_id))
            it.setData(Qt.UserRole, (v.row_id, v.column))
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.vars.setItem(r, 0, it)
            it = QTableWidgetItem(dt.render(opt.KIND_TEXT[v.kind]))
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.vars.setItem(r, 1, it)
            it = QTableWidgetItem(fmt(v.start, 6))
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.vars.setItem(r, 2, it)
            lo, hi = old.get((v.row_id, v.column), ("", ""))
            self.vars.setItem(r, 3, QTableWidgetItem(lo))
            self.vars.setItem(r, 4, QTableWidgetItem(hi))
        self.vars.resizeColumnsToContents()
        if not self._vars:
            self.status.setText(tr("Keine Variablen: Zellen im Editor mit F8 "
                                   "als Variable markieren."))

    @staticmethod
    def _cell(t, r, c) -> str:
        it = t.item(r, c)
        return it.text().strip() if it else ""

    @staticmethod
    def _num(text: str):
        text = text.strip()
        return None if text == "" else dt.parse_number(text)

    def add_operand(self, name: str = "efl", target: float = 100.0,
                    weight: float = 1.0, surface: int = 0,
                    ray: str = "0 0 0 0") -> None:
        r = self.ops.rowCount()
        self.ops.insertRow(r)
        cb = QComboBox()
        for key, (text, _) in opt.OPERANDS.items():
            cb.addItem(dt.render(text), key)
        cb.setCurrentIndex(list(opt.OPERANDS).index(name))
        self.ops.setCellWidget(r, 0, cb)
        sp = QSpinBox()
        sp.setRange(0, 999)
        sp.setValue(surface)
        self.ops.setCellWidget(r, 1, sp)
        self.ops.setItem(r, 2, QTableWidgetItem(fmt(target, 4)))
        self.ops.setItem(r, 3, QTableWidgetItem(fmt(weight, 3)))
        self.ops.setItem(r, 4, QTableWidgetItem(ray))
        self.ops.resizeColumnsToContents()

    def _remove_operand(self) -> None:
        r = self.ops.currentRow()
        self.ops.removeRow(r if r >= 0 else self.ops.rowCount() - 1)

    def settings(self) -> opt.OptSettings:
        ops = []
        for r in range(self.ops.rowCount()):
            name = self.ops.cellWidget(r, 0).currentData()
            surf = self.ops.cellWidget(r, 1).value()
            target = self._num(self._cell(self.ops, r, 2)) or 0.0
            w = self._num(self._cell(self.ops, r, 3))
            ray = [self._num(t) or 0.0
                   for t in self._cell(self.ops, r, 4).split()][:4]
            ray += [0.0] * (4 - len(ray))
            ops.append(opt.Operand(name, target, 1.0 if w is None else w,
                                   surf if opt.OPERANDS[name][1] else None,
                                   *ray))
        return opt.OptSettings(
            operands=ops, spot_weight=self.spot_weight.value(),
            rings=self.rings.value(),
            reference=self.reference.currentData(),
            max_iter=self.max_iter.value())

    def variables(self) -> list:
        out = []
        for r, v in enumerate(self._vars):
            v.lower = self._num(self._cell(self.vars, r, 3))
            v.upper = self._num(self._cell(self.vars, r, 4))
            out.append(v)
        return out

    # --- Rechnen ---------------------------------------------------------
    def evaluate(self) -> None:
        try:
            m = opt.merit_value(self.doc, self.settings())
        except Exception as e:  # noqa: BLE001
            self.status.setText(tr("Zielfunktion: {fehler}").format(
                fehler=e))
            return
        self.status.setText(tr("Zielfunktion = {wert}").format(
            wert=dt.num(m, 6)))

    def start(self, hammer: bool) -> None:
        if self._thread is not None:
            return
        self.refresh()
        vars_ = self.variables()
        st = self.settings()
        if hammer:
            st.starts = self.starts.value()
        doc = snapshot(self.doc)
        self._start_revision = self.doc.revision
        self._hammer = hammer
        self._stop.clear()
        sig = self._signals

        def cb(it, merit, x):
            sig.progress.emit(int(it), float(merit))
            return not self._stop.is_set()

        def work():
            try:
                res = opt.run(doc, st, vars_, None if hammer else cb)
                sig.done.emit(res, "")
            except Exception as e:  # noqa: BLE001
                sig.done.emit(None, f"{e}\n{traceback.format_exc()}"
                              if not isinstance(e, (ValueError,
                                                    RuntimeError))
                              else str(e))

        self._set_running(True, hammer)
        self.status.setText(tr("Globale Suche läuft …") if hammer
                            else tr("Optimierung läuft …"))
        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: float = 60.0) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _set_running(self, on: bool, hammer: bool = False) -> None:
        for b in (self.btn_merit, self.btn_opt, self.btn_hammer):
            b.setEnabled(not on)
        self.btn_stop.setEnabled(on and not hammer)

    def _progress(self, it: int, merit: float) -> None:
        self.status.setText(tr("Iteration {it}: Zielfunktion {wert}").format(
            it=it, wert=dt.num(merit, 6)))

    def _done(self, res, error: str) -> None:
        self._thread = None
        self._set_running(False)
        if res is None:
            self.status.setText(tr("Abgebrochen: {fehler}").format(
                fehler=error))
            return
        self.last = res
        text = tr("Zielfunktion {start} → {ende} nach {n} Iterationen "
                  "({grund}).").format(
            start=dt.num(res.merit_start, 6), ende=dt.num(res.merit, 6),
            n=res.iterations, grund=res.reason)
        if res.notes:
            text += " " + " ".join(res.notes)
        if self.auto_apply.isChecked():
            if self.doc.revision != self._start_revision:
                text += " " + tr("Das System wurde inzwischen geändert; "
                                 "Ergebnis nicht übernommen.")
            else:
                opt.apply(self.doc, res, tr("Hammer") if self._hammer
                          else tr("Optimierung"))
                self.applied.emit()
                text += " " + tr("Übernommen (Strg+Z nimmt es zurück).")
        self.status.setText(text)
        self.refresh()


# ---------------------------------------------------------------------------
# Glaskarte
# ---------------------------------------------------------------------------
class GlassMapDialog(QDialog):
    """nd über νd aller Gläser der Kataloge; Klick wählt ein Glas und
    zeigt seine Dispersionskurve. Gläser des Systems sind markiert."""

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Glaskarte"))
        self.setModal(False)
        self.resize(1000, 560)
        self.doc = doc
        lay = QVBoxLayout(self)
        self.figure = Figure(figsize=(9, 5), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        lay.addWidget(self.canvas, 1)
        from .plot_zoom import PlotZoom
        self.zoom = PlotZoom(self.canvas, self.figure, self)
        lay.addWidget(self.zoom.toolbar)
        self.info = QLabel(tr("Klick auf einen Punkt zeigt das Glas."))
        lay.addWidget(self.info)
        self.canvas.mpl_connect("button_press_event", self._click)
        self.points = []
        self.selected = None
        self.reload()

    def set_document(self, doc) -> None:
        self.doc = doc
        self.reload()

    def used_glasses(self) -> set:
        return {r.glass.value.upper() for r in self.doc.rows
                if r.glass.value}

    def reload(self) -> None:
        self.points = extras.glass_map(self.doc.system.catalogs)
        used = sorted(self.used_glasses())
        self.selected = used[0] if used else None
        self.draw()

    def draw(self) -> None:
        saved = self.zoom.save()
        fig = self.figure
        fig.clear()
        ax, ax2 = fig.subplots(1, 2, width_ratios=[3, 2])
        used = self.used_glasses()
        if self.points:
            vd = np.array([p.vd for p in self.points])
            nd = np.array([p.nd for p in self.points])
            ax.scatter(vd, nd, s=8, color="#7090c0")
            for p in self.points:
                if p.name.upper() in used:
                    ax.plot(p.vd, p.nd, "o", color="#c00000", ms=7)
                    ax.annotate(p.name, (p.vd, p.nd), fontsize=8,
                                xytext=(4, 4), textcoords="offset points")
        ax.set_xlim(ax.get_xlim()[::-1])          # νd fällt nach rechts
        ax.set_xlabel(tr("Abbe-Zahl νd"))
        ax.set_ylabel(tr("Brechzahl nd"))
        ax.set_title(tr("Glaskarte ({kataloge}), rot: im System").format(
            kataloge=", ".join(self.doc.system.catalogs)))
        ax.grid(True, alpha=0.3)
        if self.selected:
            try:
                wl, n = extras.dispersion_curve(self.doc.system.catalogs,
                                                self.selected)
                ax2.plot(wl * 1000.0, n, color="black")
                for w in self.doc.system.wavelength_values:
                    ax2.axvline(w * 1000.0, color="gray", lw=0.6)
                ax2.set_title(tr("Dispersion {glas}").format(
                    glas=self.selected))
            except KeyError as e:
                ax2.text(0.5, 0.5, str(e), ha="center",
                         transform=ax2.transAxes)
        ax2.set_xlabel("λ / nm")
        ax2.set_ylabel("n")
        ax2.grid(True, alpha=0.3)
        self.zoom.after_redraw(saved)
        self.canvas.draw_idle()

    def _click(self, event) -> None:
        if event.inaxes is None or not self.points or \
                event.inaxes is not self.figure.axes[0]:
            return
        ax = event.inaxes
        x0, x1 = sorted(ax.get_xlim())
        y0, y1 = sorted(ax.get_ylim())
        best = min(self.points, key=lambda p: ((p.vd - event.xdata) /
                                               (x1 - x0)) ** 2
                   + ((p.nd - event.ydata) / (y1 - y0)) ** 2)
        self.select(best.name)

    def select(self, name: str) -> None:
        self.selected = name
        p = next((q for q in self.points if q.name == name), None)
        if p is not None:
            self.info.setText(f"{p.name} ({p.catalog}): nd = "
                              f"{fmt(p.nd, 5)}, νd = {fmt(p.vd, 2)}")
        self.draw()


def slider_target(table) -> tuple | None:
    """(row_id, Spalte) der aktuellen Zelle, wenn sie für den Schieberegler
    taugt; sonst None."""
    idx = table.currentIndex()
    if not idx.isValid():
        return None
    key = table.lens_model.column_key(idx)
    doc = table.doc
    i = idx.row()
    if key not in NUMERIC_COLUMNS or i == len(doc.rows) - 1 or (
            i == 0 and key != "thickness"):
        return None
    cell = doc.rows[i].cell(key)
    if key != "radius" and not math.isfinite(float(cell.value)):
        return None
    if cell.solve is not None and not isinstance(cell.solve, Variable):
        return None
    return doc.rows[i].id, key


__all__ = ["GlassMapDialog", "OptimizeDialog", "SliderDialog",
           "slider_target"]
