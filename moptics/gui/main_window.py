"""Hauptfenster des moptics Designer."""

from __future__ import annotations

import os

from PySide6.QtCore import (
    QT_TRANSLATE_NOOP, Qt, QTimer,
)
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QLabel, QMainWindow, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)

from ..design import fileio, reports, templates
from ..design import i18n as dt
from ..design import optimize as opt
from ..design.analyses import kern_k3
from ..design.document import LensDocument, optimization_available
from ..design.examples import EXAMPLES
from . import i18n
from .i18n import tr
from .lens_table import COLUMNS, LensTable, LensTableModel, is_demo_message
from .system_dialog import SystemDialog
from .tools import GlassMapDialog, OptimizeDialog, SliderDialog, slider_target
from .views import CharacteristicsDock, FanDock, LayoutDock, SpotDock, fmt
from .views2 import AberrationDock, RayDock, ReportDock
from . import views3d
from .views3d import Layout3DDock
from .universal_dock import UniversalPlotDock
from .worker import Calculator

APP_NAME = "moptics Designer"
# Namen der Beispiele (Schlüssel in design.examples.EXAMPLES) für lupdate
_EXAMPLE_NAMES = (
    QT_TRANSLATE_NOOP("", "Achromat"),
    QT_TRANSLATE_NOOP("", "Bertele-Objektiv"),
    QT_TRANSLATE_NOOP("", "Newton-Teleskop"),
    QT_TRANSLATE_NOOP("", "Faltspiegel 90°"),
    QT_TRANSLATE_NOOP("", "Off-axis-Parabolspiegel"),
)
MODES = ("assistant", "expert")
CB_KEYS = ("decenter_x", "decenter_y", "tilt_x", "tilt_y", "tilt_z", "order")


def _filter() -> str:
    return tr("moptics-Design (*.mdesign);;Alle Dateien (*)")


def saved_mode() -> str:
    """Zuletzt gewählter Modus; beim ersten Start der Assistent
    (B.15.10 Nr. 4). ``MOPTICS_MODE`` geht vor (Tests)."""
    env = os.environ.get("MOPTICS_MODE")
    if env in MODES:
        return env
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return "assistant"
    v = i18n.settings().value("modus", "assistant")
    return v if v in MODES else "assistant"


class MainWindow(QMainWindow):
    """Linseneditor oben, Analysefenster als Docks, Statuszeile."""

    def __init__(self, doc: LensDocument | None = None, auto: bool = True):
        super().__init__()
        self.setObjectName("MainWindow")
        self.doc = doc if doc is not None else templates.lens_and_image()
        self.path: str | None = None
        self.saved_revision = self.doc.revision
        self.result = None
        self.ask = self._ask_discard          # in Tests ersetzbar

        self.table_model = LensTableModel(self.doc, self)
        self.table = LensTable(self.table_model, self)
        # Hinweis der Demo über dem Editor (System nur lesen)
        self.demo_banner = QLabel()
        self.demo_banner.setObjectName("demo_hinweis")
        self.demo_banner.setWordWrap(True)
        self.demo_banner.setStyleSheet(
            "background: #fff4ce; border: 1px solid #e0c060; padding: 6px;")
        self.demo_banner.hide()
        self.demo_box: QMessageBox | None = None
        central = QWidget(self)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.demo_banner)
        lay.addWidget(self.table)
        self.setCentralWidget(central)
        self.table_model.changed.connect(self.document_changed)
        self.table_model.message.connect(self.show_message)
        self.table_model.notice.connect(self.demo_notice)
        self.table.row_selected.connect(self._highlight)

        self.layout_dock = LayoutDock(self)
        self.spot_dock = SpotDock(self)
        self.fan_dock = FanDock(self)
        self.aberr_dock = AberrationDock(self)
        self.char_dock = CharacteristicsDock(self)
        self.ray_dock = RayDock(self)
        self.report_dock = ReportDock(self)
        self.layout3d_dock = Layout3DDock(self)
        self.universal_dock = UniversalPlotDock(self)
        self.universal_dock.doc_getter = lambda: self.doc
        self.docks = [self.layout_dock, self.layout3d_dock, self.spot_dock,
                      self.fan_dock, self.aberr_dock, self.universal_dock,
                      self.char_dock, self.ray_dock, self.report_dock]
        self.addDockWidget(Qt.BottomDockWidgetArea, self.layout_dock)
        self.tabifyDockWidget(self.layout_dock, self.layout3d_dock)
        self.layout_dock.raise_()
        self.addDockWidget(Qt.BottomDockWidgetArea, self.spot_dock)
        self.tabifyDockWidget(self.spot_dock, self.fan_dock)
        self.tabifyDockWidget(self.spot_dock, self.aberr_dock)
        self.tabifyDockWidget(self.spot_dock, self.universal_dock)
        self.spot_dock.raise_()
        self.addDockWidget(Qt.RightDockWidgetArea, self.char_dock)
        self.tabifyDockWidget(self.char_dock, self.ray_dock)
        self.tabifyDockWidget(self.char_dock, self.report_dock)
        self.char_dock.raise_()

        self.calc = Calculator(self)
        self.calc.finished.connect(self.show_result)
        self.calc.failed.connect(self._failed)
        self.calc.busy_changed.connect(self._busy)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.recompute)

        self.system_dialog: SystemDialog | None = None
        self.optimize_dialog: OptimizeDialog | None = None
        self.glass_dialog: GlassMapDialog | None = None
        self.slider_dialog: SliderDialog | None = None
        self.assistant_dialog = None
        self.mode = saved_mode()
        self._build_actions()
        self._build_status()
        self.action_auto.setChecked(auto)
        self.resize(1400, 900)
        self._restore_layout()
        self._update_title()
        self.set_mode(self.mode, save=False)
        self.recompute()

    # --- Aufbau ------------------------------------------------------------
    def _act(self, text, slot, shortcut=None, tip=None, checkable=False):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        a.setCheckable(checkable)
        a.triggered.connect(slot)
        return a

    def _build_actions(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu(tr("&Datei"))
        nm = m.addMenu(tr("&Neu"))
        self.action_assistant = self._act(
            tr("Mit dem Assistenten …"), lambda: self.open_assistant(), None,
            tr("Aufgabe wählen, Eckdaten eingeben, Startsystem anlegen"))
        nm.addAction(self.action_assistant)
        self.action_new_lens = self._act(
            tr("Linse + Bild (Einstieg)"),
            lambda: self.new(templates.lens_and_image()))
        nm.addAction(self.action_new_lens)
        nm.addAction(self._act(tr("Leer (OBJ, STO, IMA)"),
                               lambda: self.new(templates.empty())))
        nm.addSeparator()
        self.action_assistant_edit = self._act(
            tr("Eckdaten ändern …"), self.edit_assistant, None,
            tr("Assistent mit den gespeicherten Eingaben öffnen; legt ein "
               "neues System an"))
        nm.addAction(self.action_assistant_edit)
        m.addAction(self._act(tr("Ö&ffnen …"), self.open, "Ctrl+O"))
        em = m.addMenu(tr("&Beispiele"))
        for name, fn in EXAMPLES.items():
            em.addAction(self._act(tr(name),
                                   lambda _=False, f=fn: self.new(f())))
        m.addSeparator()
        self.action_save = self._act(tr("&Speichern"), self.save, "Ctrl+S")
        self.action_save_as = self._act(tr("Speichern &unter …"),
                                        self.save_as, "Ctrl+Shift+S")
        m.addAction(self.action_save)
        m.addAction(self.action_save_as)
        m.addSeparator()
        m.addAction(self._act(tr("&Beenden"), self.close, "Ctrl+Q"))

        m = mb.addMenu(tr("&Bearbeiten"))
        self.action_undo = self._act(tr("&Rückgängig"), self.undo, "Ctrl+Z")
        self.action_redo = self._act(tr("&Wiederholen"), self.redo, "Ctrl+Y")
        m.addAction(self.action_undo)
        m.addAction(self.action_redo)
        m.addSeparator()
        m.addAction(self._act(tr("Zeile einfügen"), self.table.insert_row))
        m.addAction(self._act(tr("Zeile löschen"), self.table.delete_row))
        m.addAction(self.table.action_variable)

        m = mb.addMenu(tr("&System"))
        self.action_system = self._act(
            tr("Systemdaten …"), self.open_system_dialog, "Ctrl+G",
            tr("Apertur, Felder, Wellenlängen (Zemax System Explorer)"))
        m.addAction(self.action_system)

        m = mb.addMenu(tr("&Analyse"))
        m.setToolTipsVisible(True)
        for dock in self.docks:
            a = dock.toggleViewAction()
            a.setText(dock.title)
            if dock is self.layout3d_dock and not views3d.available():
                a.setEnabled(False)
                a.setToolTip(views3d.unavailable_hint())
                a.setStatusTip(views3d.unavailable_hint())
            m.addAction(a)
        m.addSeparator()
        self.action_update = self._act(
            tr("Alle aktualisieren"), self.recompute, "F5",
            tr("Neu rechnen (Zemax Update All)"))
        self.action_auto = self._act(
            tr("Automatisch aktualisieren"), self._auto_toggled, None,
            tr("Nach jeder Eingabe neu rechnen"), checkable=True)
        m.addAction(self.action_update)
        m.addAction(self.action_auto)

        m = mb.addMenu(tr("&Werkzeuge"))
        self.action_focus = self._act(
            tr("Paraxial fokussieren"), self.focus_paraxial, "Ctrl+F",
            tr("Dicke vor der Bildebene mit Lösung M (Randstrahlhöhe 0): Bild "
               "im paraxialen Fokus (Zemax Quick Focus, paraxial)"))
        m.addAction(self.action_focus)
        self.action_quick = self._act(
            tr("Quick Focus (kleinster RMS-Spot)"), self.quick_focus,
            "Ctrl+Shift+F", tr("Bildabstand auf kleinsten RMS-Spot über alle "
                               "Felder und Wellenlängen (Zemax Quick Focus)"))
        m.addAction(self.action_quick)
        m.addSeparator()
        self.action_optimize = self._act(
            tr("Optimieren …"), self.open_optimize, "Ctrl+U",
            tr("Zielfunktion, lokale Optimierung und Hammer"))
        m.addAction(self.action_optimize)
        # Demo: keine Optimierung (der Demo-Kern hat sie nicht)
        self.action_optimize.setVisible(optimization_available())
        self.action_slider = self._act(
            tr("Schieberegler …"), self.open_slider, "Ctrl+L",
            tr("Aktuelle Zelle am Schieberegler ändern, Analysen laufen mit"))
        m.addAction(self.action_slider)
        m.addAction(self._act(tr("Glaskarte …"), self.open_glass_map, None,
                              tr("nd über νd der Glaskataloge")))
        m.addSeparator()
        gm = m.addMenu(tr("Spiegel und Kippungen"))
        gm.addAction(self._act(
            tr("Flächeneigenschaften: Tilt/Decenter …"),
            lambda: self.table.surface_properties(), "Ctrl+T",
            tr("Fläche verkippen/dezentrieren (Zemax Surface Properties)")))
        gm.addAction(self._act(
            tr("Faltspiegel einfügen …"), self.add_fold_mirror, None,
            tr("Plane Hilfsfläche wird Spiegel zwischen zwei Coordinate "
               "Breaks (Zemax Add Fold Mirror)")))
        gm.addAction(self._act(
            tr("Flächen verkippen/dezentrieren …"), self.tilt_elements, None,
            tr("Gruppe verkippen und zurück (Zemax Tilt/Decenter Elements)")))
        gm.addAction(self._act(
            tr("Flächen umkehren …"), self.reverse_elements, None,
            tr("Reihenfolge einer Gruppe umkehren (Zemax Reverse Elements)")))

        m = mb.addMenu(tr("A&nsicht"))
        self.mode_group = QActionGroup(self)
        self.mode_group.setExclusive(True)
        self.action_mode_assistant = self._act(
            tr("Assistent"), lambda: self.set_mode("assistant"), None,
            tr("Geführte Eingabe für den Einstieg"), checkable=True)
        self.action_mode_expert = self._act(
            tr("Experte"), lambda: self.set_mode("expert"), None,
            tr("Verhalten wie Zemax, ohne zusätzliche Führung"),
            checkable=True)
        for a in (self.action_mode_assistant, self.action_mode_expert):
            self.mode_group.addAction(a)
            m.addAction(a)
        m.addSeparator()
        lm = m.addMenu(tr("Sprache"))
        self.lang_group = QActionGroup(self)
        self.lang_group.setExclusive(True)
        self.lang_actions = {}
        for code, name in i18n.LANGUAGES.items():
            a = self._act(name, lambda _=False, c=code: self.set_language(c),
                          None, None, checkable=True)
            a.setChecked(code == i18n.language())
            self.lang_group.addAction(a)
            lm.addAction(a)
            self.lang_actions[code] = a

        m = mb.addMenu(tr("&Hilfe"))
        m.addAction(self._act(tr("Vorzeichenregeln"), self._signs))
        m.addAction(self._act(tr("Über"), self._about))

        mt = self.addToolBar(tr("Modus"))
        mt.setObjectName("Modusleiste")
        mt.setToolButtonStyle(Qt.ToolButtonTextOnly)
        mt.addAction(self.action_mode_assistant)
        mt.addAction(self.action_mode_expert)

        tb = self.addToolBar(tr("Werkzeuge"))
        tb.setObjectName("Werkzeugleiste")
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        tb.addAction(self.action_undo)
        tb.addAction(self.action_redo)
        tb.addSeparator()
        tb.addAction(self.action_system)
        for dock in self.docks:
            a = QAction(dock.title, self)
            a.triggered.connect(lambda _=False, d=dock: self._show_dock(d))
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(self.action_focus)
        tb.addAction(self.action_quick)
        tb.addAction(self.action_optimize)
        tb.addAction(self.action_slider)
        tb.addAction(self.action_update)
        tb.addAction(self.action_auto)
        self._update_actions()

    def _build_status(self) -> None:
        sb = self.statusBar()
        self.lbl_f = QLabel()
        self.lbl_k = QLabel()
        self.lbl_len = QLabel()
        self.btn_warn = QPushButton()
        self.btn_warn.setFlat(True)
        self.btn_warn.clicked.connect(self._show_issues)
        self.lbl_time = QLabel()
        self.lbl_engine = QLabel()
        for w in (self.lbl_f, self.lbl_k, self.lbl_len, self.btn_warn,
                  self.lbl_time, self.lbl_engine):
            sb.addPermanentWidget(w)
        self.lang_buttons = {}
        for code in i18n.LANGUAGES:
            b = QPushButton(code.upper())
            b.setObjectName(f"sprache_{code}")
            b.setCheckable(True)
            b.setFlat(True)
            b.setMaximumWidth(34)
            b.setChecked(code == i18n.language())
            b.setToolTip(tr("Sprache: {name}").format(
                name=i18n.LANGUAGES[code]))
            b.clicked.connect(lambda _=False, c=code: self.set_language(c))
            sb.addPermanentWidget(b)
            self.lang_buttons[code] = b

    def _show_dock(self, dock) -> None:
        dock.show()
        dock.raise_()

    # --- Dokument ----------------------------------------------------------
    def set_document(self, doc: LensDocument, path: str | None = None):
        self.doc = doc
        self.path = path
        self.saved_revision = doc.revision
        self.result = None
        self.calc.reset()
        self.table_model.set_document(doc)
        if self.system_dialog is not None:
            self.system_dialog.set_document(doc)
        for dlg in (self.optimize_dialog, self.glass_dialog):
            if dlg is not None:
                dlg.set_document(doc)
        if self.slider_dialog is not None:
            self.slider_dialog.close()
            self.slider_dialog = None
        self._update_title()
        self._update_actions()
        if hasattr(self, "mode"):
            self.update_columns()
        self.recompute()

    def document_changed(self) -> None:
        self._update_title()
        self._update_actions()
        if hasattr(self, "mode"):
            self.update_columns()
        if self.system_dialog is not None and self.system_dialog.isVisible():
            self.system_dialog.load()
        od = self.optimize_dialog
        if od is not None and od.isVisible() and od._thread is None:
            od.refresh()
        if self.action_auto.isChecked():
            self.timer.start()

    def _update_title(self) -> None:
        name = os.path.basename(self.path) if self.path else self.doc.title
        star = "*" if self.doc.revision != self.saved_revision else ""
        ro = (" " + tr("(nur lesen)")
              if getattr(self.doc, "read_only", False) else "")
        self.setWindowTitle(f"{name}{star}{ro} – {APP_NAME}")

    def _update_actions(self) -> None:
        self.action_undo.setEnabled(self.doc.can_undo)
        self.action_redo.setEnabled(self.doc.can_redo)
        u, r = self.doc.undo_label, self.doc.redo_label
        self.action_undo.setText(tr("Rückgängig") + (
            f": {dt.render(u)}" if u else ""))
        self.action_redo.setText(tr("Wiederholen") + (
            f": {dt.render(r)}" if r else ""))
        if hasattr(self, "action_assistant_edit"):
            self.action_assistant_edit.setEnabled(
                bool(getattr(self.doc, "assistant", None)))
        # Demo: System mit mehr Flächen als erlaubt nur als Tabelle ansehen
        ro = bool(getattr(self.doc, "read_only", False))
        for a in ("action_save", "action_save_as", "action_optimize",
                  "action_slider", "action_focus", "action_quick"):
            if hasattr(self, a):
                getattr(self, a).setEnabled(not ro)
        if ro:
            self.demo_banner.setText(dt.render(self.doc.read_only_message()))
        self.demo_banner.setVisible(ro)

    def _ask_discard(self) -> bool:
        if (self.doc.revision == self.saved_revision
                or getattr(self.doc, "read_only", False)):
            return True
        # Knöpfe selbst beschriftet: Die Standardknöpfe übersetzt Qt nur mit
        # passender qtbase_*.qm, die nicht jede Installation findet.
        box = self._discard_box()
        box.exec()
        clicked = box.clickedButton()
        if clicked is box.save_button:
            return self.save()
        return clicked is box.discard_button

    def _discard_box(self) -> QMessageBox:
        """Rückfrage vor dem Verwerfen wie Zemax: Speichern, Nicht
        speichern, Abbrechen."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(APP_NAME)
        box.setText(tr("Änderungen an „{title}“ speichern?").format(
            title=self.doc.title or tr("Unbenannt")))
        box.setInformativeText(tr("Ohne Speichern gehen die Änderungen "
                                  "verloren."))
        box.save_button = box.addButton(tr("Speichern"),
                                        QMessageBox.AcceptRole)
        box.discard_button = box.addButton(tr("Nicht speichern"),
                                           QMessageBox.DestructiveRole)
        box.cancel_button = box.addButton(tr("Abbrechen"),
                                          QMessageBox.RejectRole)
        box.setDefaultButton(box.save_button)
        box.setEscapeButton(box.cancel_button)
        return box

    def new(self, doc: LensDocument) -> None:
        if self.ask():
            self.set_document(doc)

    def open(self, path: str | None = None) -> None:
        if not self.ask():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, tr("Öffnen"), "",
                                                  _filter())
            if not path:
                return
        try:
            doc = fileio.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME,
                                tr("Öffnen fehlgeschlagen:\n{e}").format(e=e))
            return
        self.set_document(doc, path)

    def save(self) -> bool:
        if not self.path:
            return self.save_as()
        return self._write(self.path)

    def save_as(self, path: str | None = None) -> bool:
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, tr("Speichern unter"), "", _filter())
            if not path:
                return False
        if not path.lower().endswith(fileio.SUFFIX):
            path += fileio.SUFFIX
        return self._write(path)

    def _write(self, path: str) -> bool:
        try:
            fileio.save(self.doc, path)
        except ValueError as e:
            self.demo_notice(str(e))
            return False
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, tr(
                "Speichern fehlgeschlagen:\n{e}").format(e=e))
            return False
        self.path = path
        self.saved_revision = self.doc.revision
        self._update_title()
        self.show_message(tr("Gespeichert: {path}").format(path=path))
        return True

    # --- Befehle -----------------------------------------------------------
    def undo(self) -> None:
        if self.doc.can_undo:
            label = self.doc.undo()
            self.table_model.refresh()
            self.document_changed()
            self.show_message(tr("Rückgängig: {label}").format(
                label=dt.render(label)))

    def redo(self) -> None:
        if self.doc.can_redo:
            label = self.doc.redo()
            self.table_model.refresh()
            self.document_changed()
            self.show_message(tr("Wiederholt: {label}").format(
                label=dt.render(label)))

    def focus_paraxial(self) -> None:
        try:
            self.doc.focus_paraxial()
        except ValueError as e:
            self.show_message(str(e))
            return
        self.table_model.refresh()
        self.document_changed()
        self.show_message(tr("Bildebene im paraxialen Fokus (Lösung M auf "
                             "der letzten Dicke)."))

    def quick_focus(self) -> None:
        try:
            res = opt.quick_focus(self.doc)
        except (ValueError, RuntimeError) as e:
            self.show_message(str(e))
            return
        self.table_model.refresh()
        self.document_changed()
        self.show_message(tr(
            "Quick Focus: Bildabstand {t0} → {t1}, RMS-Spot {m0} → {m1}"
        ).format(t0=fmt(res['thickness_start'], 4),
                 t1=fmt(res['thickness'], 4, 'mm'),
                 m0=fmt(res['merit_start'] * 1000, 2),
                 m1=fmt(res['merit'] * 1000, 2, 'µm')))

    def open_optimize(self) -> None:
        if not optimization_available():
            return
        if self.optimize_dialog is None:
            self.optimize_dialog = OptimizeDialog(self.doc, self)
            self.optimize_dialog.applied.connect(self._system_applied)
            self.optimize_dialog.message.connect(self.show_message)
        else:
            self.optimize_dialog.refresh()
        self.optimize_dialog.show()
        self.optimize_dialog.raise_()

    def open_slider(self) -> None:
        target = slider_target(self.table)
        if target is None:
            self.show_message(tr("Schieberegler: erst eine Zahlenzelle "
                                 "ohne Lösung (außer V) auswählen."))
            return
        if self.slider_dialog is not None:
            self.slider_dialog.close()
        self.slider_dialog = SliderDialog(self.doc, *target, self)
        self.slider_dialog.changed.connect(self._system_applied)
        self.slider_dialog.message.connect(self.show_message)
        self.slider_dialog.show()

    # --- Spiegel und Kippungen -------------------------------------------
    def _current_row(self) -> int | None:
        idx = self.table.currentIndex()
        return idx.row() if idx.isValid() else None

    def _tool(self, fn, *args) -> bool:
        from ..design import lens_tools  # noqa: F401
        try:
            fn(*args)
        except (ValueError, KeyError, IndexError) as e:
            m = e.args[0] if e.args else e
            if is_demo_message(m):
                self.demo_notice(str(m))
            else:
                self.show_message(str(m))
            return False
        self.table_model.refresh()
        self.document_changed()
        return True

    def add_fold_mirror(self) -> None:
        from ..design import lens_tools
        from .geometry_dialogs import FoldMirrorDialog
        dlg = FoldMirrorDialog(self.doc, self._current_row(), self)
        if dlg.row.count() == 0:
            self.show_message(tr("Keine plane Hilfsfläche in Luft "
                                 "vorhanden; erst eine Zeile einfügen "
                                 "(Einfg)."))
            return
        if dlg.exec():
            rid, angle, axis = dlg.values()
            self._tool(lens_tools.add_fold_mirror, self.doc, rid, angle,
                       axis)

    def tilt_elements(self) -> None:
        from ..design import lens_tools
        from .geometry_dialogs import TiltElementsDialog
        dlg = TiltElementsDialog(self.doc, self._current_row(), self)
        if dlg.exec():
            a, b, td = dlg.values()
            self._tool(lens_tools.tilt_decenter_elements, self.doc, a, b,
                       td.decenter_x, td.decenter_y, td.tilt_x, td.tilt_y,
                       td.tilt_z, td.order)

    def reverse_elements(self) -> None:
        from ..design import lens_tools
        from .geometry_dialogs import ReverseDialog
        dlg = ReverseDialog(self.doc, self._current_row(), self)
        if dlg.exec():
            a, b = dlg.values()
            self._tool(lens_tools.reverse_elements, self.doc, a, b)

    def open_glass_map(self) -> None:
        if self.glass_dialog is None:
            self.glass_dialog = GlassMapDialog(self.doc, self)
        else:
            self.glass_dialog.reload()
        self.glass_dialog.show()
        self.glass_dialog.raise_()

    def open_system_dialog(self) -> None:
        if self.system_dialog is None:
            self.system_dialog = SystemDialog(self.doc, self)
            self.system_dialog.applied.connect(self._system_applied)
            self.system_dialog.message.connect(self.show_message)
        else:
            self.system_dialog.load()
        self.system_dialog.show()
        self.system_dialog.raise_()

    def _system_applied(self) -> None:
        self.table_model.refresh()
        self.document_changed()

    def _auto_toggled(self, on: bool) -> None:
        if on:
            self.recompute()

    # --- Rechnen und Anzeigen ---------------------------------------------
    def recompute(self) -> None:
        self.timer.stop()
        self.calc.submit(self.doc)

    def _busy(self, busy: bool) -> None:
        for d in self.docks:
            d.set_busy(busy)

    def _failed(self, text: str) -> None:
        self.show_message(tr("Rechnung fehlgeschlagen (Details in der "
                             "Konsole)"))
        print(text)

    def show_result(self, result) -> None:
        self.result = result
        self.table_model.set_result(result)
        for d in self.docks:
            d.show_result(result)
        m = result.model
        c = m.characteristics if m is not None else None
        if c is None:
            self.lbl_f.setText(tr("f′ –"))
            self.lbl_k.setText("")
        elif c.afocal:
            self.lbl_f.setText(tr("afokal, Γ = {g}").format(
                g=fmt(c.angular_magnification, 3)))
            self.lbl_k.setText("")
        else:
            self.lbl_f.setText(f"f′ = {fmt(c.f_prime, 3, 'mm')}")
            self.lbl_k.setText(f"k = {fmt(c.f_number, 2)}")
        bl = reports.build_length(m) if m is not None else None
        self.lbl_len.setText("" if bl is None else tr(
            "Baulänge {b}").format(b=fmt(bl, 2, 'mm')))
        n_err = sum(1 for i in result.issues if i.level == "Fehler")
        n_warn = len(result.issues) - n_err
        self.btn_warn.setText(
            tr("Fehler: {e}, Warnungen: {w}").format(e=n_err, w=n_warn)
            if result.issues else tr("keine Warnungen"))
        self.btn_warn.setStyleSheet("color: #b00000;" if n_err else (
            "color: #a06000;" if n_warn else "color: gray;"))
        self.lbl_time.setText(f"{result.seconds * 1000:.0f} ms")
        self.lbl_engine.setText(tr("Kern") if result.engine == "kern" else
                                tr("numpy (langsamer Modus)"))

    def _highlight(self, row: int) -> None:
        self.layout_dock.highlight = row if row > 0 else None
        if self.layout_dock.result is not None and \
                self.layout_dock.isVisible():
            self.layout_dock.redraw()

    def _show_issues(self) -> None:
        if self.result is None or not self.result.issues:
            return
        lines = []
        for i in self.result.issues:
            where = ""
            if i.row_id is not None:
                try:
                    where = tr(" (Fläche {s})").format(
                        s=self.doc.label(i.row_id))
                except KeyError:
                    where = ""
            lines.append(f"{dt.level_text(i.level)}: "
                         f"{dt.render(i.text)}{where}")
        QMessageBox.information(self, tr("Meldungen"), "\n".join(lines))

    def show_message(self, text: str) -> None:
        self.statusBar().showMessage(text, 8000)

    def demo_notice(self, text: str) -> None:
        """Hinweis auf die Grenze der Demo: Statuszeile und ein Fenster,
        das die Arbeit nicht blockiert."""
        self.show_message(text)
        box = self.demo_box
        if box is None:
            box = QMessageBox(QMessageBox.Information, APP_NAME, "",
                              QMessageBox.Ok, self)
            box.setObjectName("demo_box")
            self.demo_box = box
        box.setText(text)
        if not box.isVisible():
            box.open()

    def _signs(self) -> None:
        QMessageBox.information(
            self, tr("Vorzeichenregeln"),
            tr("Licht läuft in +z (von links nach rechts).\n"
               "Radius > 0: Krümmungsmittelpunkt rechts der Fläche.\n"
               "Dicke > 0: nächste Fläche liegt rechts.\n"
               "Spiegel (Glas MIRROR): danach läuft das Licht in −z, die "
               "Dicken sind negativ; Radien gelten weiter im lokalen "
               "System.\n"
               "Coordinate Break: Tilt rechtshändig um die positiven Achsen, "
               "Order 0 = erst Decenter, dann Tilt x, y, z.\n"
               "Längen in mm, Wellenlängen in µm, Feldwinkel in Grad.\n"
               "Kenngrößen nach DIN 1335 wie in der Formelsammlung."))

    def _about(self) -> None:
        eng = tr("Rust-Kern (K3)") if kern_k3() else tr(
            "numpy (Kern nicht gebaut)")
        QMessageBox.about(self, APP_NAME, tr(
            "{app}\nLehrwerkzeug für die Vorlesung Technische Optik, HAW "
            "Kiel.\nRechenweg: {eng}").format(app=APP_NAME, eng=eng))

    # --- Assistent und Modus (GUI_KONZEPT B.15) ---------------------------
    def set_mode(self, mode: str, save: bool = True) -> None:
        """Assistent oder Experte. Der Modus ändert nur, was zusätzlich
        angezeigt wird; gerechnet wird gleich (B.15.1)."""
        if mode not in MODES:
            raise ValueError(mode)
        self.mode = mode
        assistant = mode == "assistant"
        self.action_mode_assistant.setChecked(assistant)
        self.action_mode_expert.setChecked(not assistant)
        # Strg+N: Assistent bzw. Vorlage „Linse + Bild“
        self.action_assistant.setShortcut(
            QKeySequence("Ctrl+N") if assistant else QKeySequence())
        self.action_new_lens.setShortcut(
            QKeySequence() if assistant else QKeySequence("Ctrl+N"))
        self.update_columns()
        if save and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            i18n.settings().setValue("modus", mode)

    def update_columns(self) -> None:
        """Spalten der Koordinatenbrüche im Assistenzmodus nur, wenn das
        System einen enthält (leere Spalten ausblenden)."""
        has_cb = any(r.kind == "COORDBRK" for r in self.doc.rows)
        hide = self.mode == "assistant" and not has_cb
        for j, col in enumerate(COLUMNS):
            if col[1] in CB_KEYS:
                self.table.setColumnHidden(j, hide)

    def open_assistant(self, task_id=None, values=None) -> bool:
        from .assistant import AssistantWizard
        dlg = AssistantWizard(self, task_id, values)
        self.assistant_dialog = dlg
        ok = bool(dlg.exec())
        if ok and dlg.document is not None:
            self.apply_assistant(dlg.document)
        return ok

    def edit_assistant(self) -> bool:
        a = getattr(self.doc, "assistant", None)
        if not a:
            return False
        return self.open_assistant(a.get("task"), a.get("inputs"))

    def apply_assistant(self, new: LensDocument) -> None:
        """Startsystem des Assistenten übernehmen: ein Rückgängig-Schritt im
        aktuellen Dokument (B.15.1). Die Verbindung zur Datei wird gelöst,
        damit Speichern die alte Datei nicht überschreibt."""
        doc = self.doc
        if getattr(doc, "read_only", False):
            # das gesperrte System bleibt unverändert; neues Dokument
            self.set_document(new)
            for d in (self.layout_dock, self.spot_dock, self.char_dock):
                d.show()
                d.raise_()
            return

        def fn():
            doc.title = new.title
            doc.notes = new.notes
            doc.system = new.system
            doc.rows = new.rows
            doc._next_id = new._next_id
            doc.assistant = getattr(new, "assistant", None)

        doc._change(dt.Msg("assistant.undo.create", name=new.title), fn)
        self.path = None
        self.table_model.refresh()
        self.document_changed()
        if self.system_dialog is not None:
            self.system_dialog.load()
        for d in (self.layout_dock, self.spot_dock, self.char_dock):
            d.show()
            d.raise_()
        self.recompute()

    # --- Sprache (B.15.6) -------------------------------------------------
    def set_language(self, lang: str):
        """Sprache umschalten: Übersetzer tauschen und das Hauptfenster neu
        aufbauen. Dokument, Rückgängig-Stapel, Datei und Fensteranordnung
        bleiben. Liefert das neue Fenster (oder self, wenn nichts zu tun
        ist)."""
        if lang == i18n.language():
            for c, b in self.lang_buttons.items():
                b.setChecked(c == lang)
            return self
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            i18n.save_language(lang)
        state, geom = self.saveState(), self.saveGeometry()
        for dlg in (self.system_dialog, self.optimize_dialog,
                    self.glass_dialog, self.slider_dialog):
            if dlg is not None:
                dlg.close()
        i18n.install(lang)
        new = MainWindow(self.doc, auto=self.action_auto.isChecked())
        new.path = self.path
        new.saved_revision = self.saved_revision
        new.ask = self.ask if self.ask != self._ask_discard else new.ask
        new.calc.settings = self.calc.settings
        new.restoreGeometry(geom)
        new.restoreState(state)
        new.set_mode(self.mode, save=False)
        new._update_title()
        app = QApplication.instance()
        if app is not None:
            app.setProperty("designer_window", None)
            app._designer_window = new
        new.show() if self.isVisible() else None
        self.ask = lambda: True
        self.close()
        return new

    # --- Fensteranordnung (QSettings) -------------------------------------
    def _restore_layout(self) -> None:
        state = i18n.settings().value("windowState")
        if state is not None and os.environ.get("QT_QPA_PLATFORM") != \
                "offscreen":
            self.restoreState(state)

    def closeEvent(self, event) -> None:
        if not self.ask():
            event.ignore()
            return
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            i18n.settings().setValue("windowState", self.saveState())
        if self.optimize_dialog is not None:
            self.optimize_dialog.stop()
            self.optimize_dialog.wait(5.0)
        self.calc.wait(5000)
        self.layout3d_dock.shutdown()
        event.accept()


__all__ = ["MainWindow"]
