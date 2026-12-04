"""Assistent „Neues System“ (GUI_KONZEPT B.15.3).

Vier Seiten: Aufgabe, Eckdaten, Licht, Übersicht. Die Formulare entstehen
aus den Eingabebeschreibungen in :mod:`moptics.design.assistant.tasks`;
hier steht keine Optik. Ergebnis ist ein gewöhnliches Dokument, das das
Hauptfenster als ein Rückgängig-Schritt übernimmt.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QCompleter, QFormLayout, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QWizard, QWizardPage,
)

from ..design import i18n as dt
from ..design.assistant import TASKS, build, normalize, validate
from ..design.assistant.tasks import light_sources, source_name
from .i18n import tr

_HELP_STYLE = "color: #666; font-size: 8pt;"
_ERR_STYLE = "color: #b00000;"


def _num_text(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if math.isinf(v):
            return "∞"
        return dt.decimal(f"{float(v):.6g}").replace("−", "-")
    return str(v)


def _nums_text(vs) -> str:
    return "; ".join(_num_text(v) for v in vs)


def _glass_names() -> list[str]:
    try:
        from ..design.solve import _catalog
        cat = _catalog("SCHOTT")
        names = getattr(cat, "names", None)
        if callable(names):
            return sorted(names())
        if hasattr(cat, "glasses"):
            return sorted(cat.glasses)
    except Exception:  # noqa: BLE001
        pass
    return []


# ---------------------------------------------------------------------------
class TaskPage(QWizardPage):
    """Seite 1: Aufgabe wählen."""

    def __init__(self, wizard):
        super().__init__()
        self.wiz = wizard
        self.setTitle(tr("Was wollen Sie bauen?"))
        self.setSubTitle(tr("Wählen Sie eine Aufgabe. Danach steht alles im "
                            "Linsendaten-Editor und lässt sich ändern."))
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        for k, (tid, task) in enumerate(TASKS.items()):
            b = QPushButton(f"{task.name}\n{task.summary}")
            b.setCheckable(True)
            b.setMinimumHeight(56)
            b.setObjectName(f"task_{tid}")
            b.setStyleSheet("text-align: left; padding: 6px;")
            self.group.addButton(b)
            self.buttons[tid] = b
            b.toggled.connect(lambda on, t=tid: on and self._chosen(t))
            grid.addWidget(b, k // 4, k % 4)
        lay.addLayout(grid)
        self.desc = QLabel()
        self.desc.setWordWrap(True)
        self.desc.setStyleSheet("background: #eef4fb; border: 1px solid "
                                "#b9cde6; padding: 8px;")
        lay.addWidget(self.desc)
        lay.addStretch(1)

    def _chosen(self, tid: str) -> None:
        self.wiz.set_task(tid)
        task = TASKS[tid]
        ref = ", ".join(task.skript)
        self.desc.setText(task.description + (
            "\n" + tr("Skript: {ref}").format(ref=ref) if ref else ""))
        self.completeChanged.emit()

    def initializePage(self) -> None:
        tid = self.wiz.task_id
        if tid in self.buttons:
            self.buttons[tid].setChecked(True)
            self._chosen(tid)

    def isComplete(self) -> bool:
        return self.wiz.task_id is not None


# ---------------------------------------------------------------------------
class _Form(QWidget):
    """Formular für eine Liste von Eingaben."""

    changed = Signal()

    def __init__(self, inputs, values: dict, parent=None):
        super().__init__(parent)
        self.inputs = inputs
        self.widgets: dict[str, QWidget] = {}
        self.rows: dict[str, tuple] = {}
        self.form = QFormLayout(self)
        self.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        glasses = None
        for inp in inputs:
            v = values.get(inp.key, inp.default)
            if inp.kind == "choice":
                w = QComboBox()
                for c in inp.choices:
                    w.addItem(inp.choice_label(c), c)
                w.setCurrentIndex(max(0, list(inp.choices).index(v)
                                      if v in inp.choices else 0))
                w.currentIndexChanged.connect(self.changed)
            elif inp.kind == "bool":
                w = QCheckBox(inp.label)
                w.setChecked(bool(v))
                w.toggled.connect(self.changed)
            elif inp.kind == "source":
                w = QComboBox()
                for sid in light_sources():
                    w.addItem(source_name(sid), sid)
                i = w.findData(v)
                w.setCurrentIndex(max(0, i))
                w.currentIndexChanged.connect(self.changed)
            else:
                w = QLineEdit(_nums_text(v) if inp.kind == "numbers"
                              else _num_text(v))
                if inp.kind == "glass":
                    if glasses is None:
                        glasses = _glass_names()
                    if glasses:
                        comp = QCompleter(glasses, w)
                        comp.setCaseSensitivity(Qt.CaseInsensitive)
                        w.setCompleter(comp)
                w.textChanged.connect(self.changed)
            w.setObjectName(f"input_{inp.key}")
            if inp.help:
                w.setToolTip(inp.help)
            field = QWidget()
            fl = QVBoxLayout(field)
            fl.setContentsMargins(0, 0, 0, 0)
            fl.setSpacing(1)
            line = QHBoxLayout()
            line.addWidget(w, 1)
            if inp.unit:
                line.addWidget(QLabel(inp.unit))
            fl.addLayout(line)
            if inp.help:
                h = QLabel(inp.help)
                h.setWordWrap(True)
                h.setStyleSheet(_HELP_STYLE)
                fl.addWidget(h)
            label = None if inp.kind == "bool" else QLabel(inp.label)
            if label is None:
                self.form.addRow(field)
            else:
                self.form.addRow(label, field)
            self.widgets[inp.key] = w
            self.rows[inp.key] = (label, field)
        self.changed.connect(self.update_visibility)

    def values(self) -> dict:
        out = {}
        for inp in self.inputs:
            w = self.widgets[inp.key]
            if isinstance(w, QComboBox):
                out[inp.key] = w.currentData()
            elif isinstance(w, QCheckBox):
                out[inp.key] = w.isChecked()
            else:
                out[inp.key] = w.text()
        return out

    def update_visibility(self, task=None) -> None:
        vals = self.values()
        for inp in self.inputs:
            vis = inp.visible is None or vals.get(inp.visible[0]) == \
                inp.visible[1]
            label, field = self.rows[inp.key]
            if label is not None:
                label.setVisible(vis)
            field.setVisible(vis)


class InputsPage(QWizardPage):
    """Seite 2: Eckdaten der Aufgabe (dazu die Option „Strahlengang
    falten“)."""

    def __init__(self, wizard):
        super().__init__()
        self.wiz = wizard
        self.lay = QVBoxLayout(self)
        self.form: _Form | None = None
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(_ERR_STYLE)
        self.lay.addWidget(self.error)

    def initializePage(self) -> None:
        task = TASKS[self.wiz.task_id]
        self.setTitle(tr("Eckdaten: {name}").format(name=task.name))
        self.setSubTitle(tr("Zahlen mit Komma oder Punkt. Längen in mm, "
                            "Winkel in Grad."))
        if self.form is not None:
            self.form.setParent(None)
            self.form.deleteLater()
        inputs = [i for i in task.all_inputs() if i.kind != "source"]
        self.form = _Form(inputs, self.wiz.values, self)
        self.form.changed.connect(self._changed)
        self.lay.insertWidget(0, self.form)
        self.form.update_visibility()
        self._changed()

    def _changed(self) -> None:
        self.wiz.values.update(self.form.values())
        task = TASKS[self.wiz.task_id]
        errs = [e for e in validate(task, self.wiz.values)
                if not e.key.startswith("assistant.error.glass")
                or True]
        self.error.setText("\n".join(errs))
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return self.form is not None and not validate(
            TASKS[self.wiz.task_id], self.wiz.values)


class LightPage(QWizardPage):
    """Seite 3: Lichtquelle statt Wellenlängenliste."""

    def __init__(self, wizard):
        super().__init__()
        self.wiz = wizard
        self.setTitle(tr("Licht"))
        self.setSubTitle(tr("Wählen Sie die Lichtquelle. Sie legt die "
                            "Wellenlängen fest."))
        lay = QFormLayout(self)
        self.combo = QComboBox()
        self.combo.setObjectName("input_source")
        for sid in light_sources():
            self.combo.addItem(source_name(sid), sid)
        self.combo.currentIndexChanged.connect(self._changed)
        lay.addRow(tr("Lichtquelle"), self.combo)
        self.wl = QLabel()
        lay.addRow(tr("Wellenlängen"), self.wl)
        hint = QLabel(tr("Eigene Wellenlängen tragen Sie danach in den "
                         "Systemdaten ein (System → Systemdaten)."))
        hint.setWordWrap(True)
        hint.setStyleSheet(_HELP_STYLE)
        lay.addRow(hint)

    def initializePage(self) -> None:
        sid = self.wiz.values.get("source",
                                  TASKS[self.wiz.task_id].source)
        self.combo.setCurrentIndex(max(0, self.combo.findData(sid)))
        self._changed()

    def _changed(self) -> None:
        sid = self.combo.currentData()
        self.wiz.values["source"] = sid
        src = light_sources().get(sid, {})
        wls = src.get("wellenlaengen", [])
        self.wl.setText(", ".join(dt.num(w * 1000, 5, "nm") for w in wls))


class SummaryPage(QWizardPage):
    """Seite 4: Übersicht der Zeilen und Kenngrößen."""

    def __init__(self, wizard):
        super().__init__()
        self.wiz = wizard
        self.setTitle(tr("Übersicht"))
        lay = QVBoxLayout(self)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [tr("Fläche"), tr("Kommentar"), tr("Radius"), tr("Dicke"),
             tr("Glas")])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setMinimumSectionSize(90)
        lay.addWidget(self.table, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        note = QLabel(tr("Alles steht danach im Linsendaten-Editor. Mit "
                         "Strg+Z machen Sie den Assistenten rückgängig."))
        note.setWordWrap(True)
        note.setStyleSheet("background: #eef4fb; border: 1px solid #b9cde6;"
                           " padding: 6px;")
        lay.addWidget(note)
        self.doc = None

    def initializePage(self) -> None:
        self.doc = None
        self.table.setRowCount(0)
        try:
            doc = build(self.wiz.task_id, self.wiz.values)
        except ValueError as e:
            self.info.setText(str(e))
            self.info.setStyleSheet(_ERR_STYLE)
            self.completeChanged.emit()
            return
        self.info.setStyleSheet("")
        self.doc = doc
        last = len(doc.rows) - 1
        for i, r in enumerate(doc.rows):
            self.table.insertRow(i)
            rad = (dt.num(float(r.focal_length.value), 6) + " (f′)"
                   if r.kind == "PARAXIAL" else
                   ("" if r.kind == "COORDBRK" else
                    dt.num(float(r.radius.value), 6)))
            th = "" if i == last else dt.num(float(r.thickness.value), 6)
            if r.thickness.solve is not None:
                th = (th + " M").strip()
            cells = [doc.label(i), r.comment, rad, th, str(r.glass.value)]
            for j, c in enumerate(cells):
                self.table.setItem(i, j, QTableWidgetItem(c))
        self.table.resizeColumnsToContents()
        self.info.setText(_characteristics_text(doc))
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return self.doc is not None


def _characteristics_text(doc) -> str:
    try:
        from ..design.analyses import Settings, compute
        r = compute(doc, Settings())
        c = r.model.characteristics
    except Exception:  # noqa: BLE001
        return ""
    if c is None:
        return ""
    if c.afocal:
        return tr("Afokales System, Vergrößerung Γ′ = {g}").format(
            g=dt.num(c.matrix[1, 1], 4))
    parts = [tr("Brennweite f′ = {f}").format(f=dt.num(c.efl, 5, "mm"))]
    if doc.system.aperture_type in ("EPD", "FNUM") and \
            math.isfinite(c.f_number):
        parts.append(tr("Blendenzahl k = {k}").format(
            k=dt.num(c.f_number, 3)))
    return " · ".join(parts)


# ---------------------------------------------------------------------------
class AssistantWizard(QWizard):
    """Assistent „Neues System“. Nach ``exec()`` liegt das Dokument in
    :attr:`document` (oder None)."""

    def __init__(self, parent=None, task_id: str | None = None,
                 values: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Neues System – Assistent"))
        self.setWizardStyle(QWizard.ModernStyle)
        self.setOption(QWizard.NoBackButtonOnStartPage, True)
        self.setButtonText(QWizard.NextButton, tr("Weiter"))
        self.setButtonText(QWizard.BackButton, tr("Zurück"))
        self.setButtonText(QWizard.FinishButton, tr("Fertig"))
        self.setButtonText(QWizard.CancelButton, tr("Abbrechen"))
        self.task_id: str | None = None
        self.values: dict = {}
        self.document = None
        self.task_page = TaskPage(self)
        self.inputs_page = InputsPage(self)
        self.light_page = LightPage(self)
        self.summary_page = SummaryPage(self)
        for p in (self.task_page, self.inputs_page, self.light_page,
                  self.summary_page):
            self.addPage(p)
        self.resize(820, 620)
        if task_id is not None:
            self.set_task(task_id, values)
            if values:
                self.setStartId(1)

    def set_task(self, tid: str, values: dict | None = None) -> None:
        if tid != self.task_id or values is not None:
            self.task_id = tid
            task = TASKS[tid]
            base = task.defaults()
            if values:
                base.update(normalize(task, values))
            self.values = base

    def accept(self) -> None:
        self.document = self.summary_page.doc
        super().accept()


__all__ = ["AssistantWizard"]
