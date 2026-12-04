"""Oberfläche moptics.gui (Qt, ohne Bildschirm: QT_QPA_PLATFORM=offscreen)."""

import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(
        os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt  # noqa: E402

from moptics.design import fileio, templates  # noqa: E402
from moptics.design.analyses import kern_k3  # noqa: E402
from moptics.design.document import (  # noqa: E402
    Cell, LensDocument, SurfaceRow, SystemData, Variable,
)
from moptics.design.examples import achromat, bertele  # noqa: E402
from moptics.gui.app import wait_for_result  # noqa: E402
from moptics.gui.lens_table import COLUMNS  # noqa: E402
from moptics.gui.main_window import MainWindow  # noqa: E402
from moptics.gui.views import characteristics_html, fmt  # noqa: E402
from moptics.gui.worker import Calculator, snapshot  # noqa: E402

pytestmark = pytest.mark.filterwarnings(
    "ignore:constrained_layout not applied")

COL = {key: i for i, (_, key, _) in enumerate(COLUMNS)}


@pytest.fixture
def win(qtbot):
    w = MainWindow(templates.lens_and_image())
    w.ask = lambda: True
    qtbot.addWidget(w)
    w.show()
    assert wait_for_result(w)
    yield w
    w.calc.wait()


def _edit(w, row, key, value):
    m = w.table_model
    return m.setData(m.index(row, COL[key]), value, Qt.EditRole)


def test_start_mit_vorlage(win):
    r = win.result
    assert r is not None and r.model.ok
    assert r.revision == win.doc.revision
    assert "f′ =" in win.lbl_f.text()
    assert win.table_model.rowCount() == 4
    # Lösung M sichtbar, aufgelöster Wert statt gespeichertem
    text = win.table_model.data(win.table_model.index(2, COL["thickness"]))
    assert text.endswith("M")
    assert "Linse + Bild" in win.windowTitle()


def test_zelle_bearbeiten_undo_redo(win):
    old = win.doc.row("s1").radius.value
    assert _edit(win, 1, "radius", "80,5")      # Dezimalkomma
    assert win.doc.row("s1").radius.value == 80.5
    assert "*" in win.windowTitle()
    assert wait_for_result(win)
    assert win.result.revision == win.doc.revision
    win.undo()
    assert win.doc.row("s1").radius.value == old
    win.redo()
    assert win.doc.row("s1").radius.value == 80.5
    # Strg+Z / Strg+Y hängen an den Aktionen
    assert win.action_undo.shortcut().toString() == "Ctrl+Z"
    assert win.action_redo.shortcut().toString() == "Ctrl+Y"


def test_ungueltige_eingabe_meldet_klartext(win, qtbot):
    msgs = []
    win.table_model.message.connect(msgs.append)
    rev = win.doc.revision
    assert not _edit(win, 1, "radius", "abc")
    assert win.doc.revision == rev
    assert msgs


def test_f8_variable(win):
    win.table.setCurrentIndex(win.table_model.index(1, COL["radius"]))
    win.table.action_variable.trigger()
    assert isinstance(win.doc.row("s1").radius.solve, Variable)
    assert win.table_model.data(
        win.table_model.index(1, COL["radius"])).endswith("V")
    assert win.table.action_variable.shortcut().toString() == "F8"
    win.table.action_variable.trigger()
    assert win.doc.row("s1").radius.solve is None
    # nicht erlaubt: Glas
    rev = win.doc.revision
    win.table.setCurrentIndex(win.table_model.index(1, COL["glass"]))
    win.table.action_variable.trigger()
    assert win.doc.revision == rev


def test_zeilen_einfuegen_loeschen(win):
    n = len(win.doc.rows)
    win.table.setCurrentIndex(win.table_model.index(2, COL["radius"]))
    win.table.insert_row()
    assert len(win.doc.rows) == n + 1
    assert win.table_model.rowCount() == n + 1
    win.undo()
    assert len(win.doc.rows) == n


def test_systemdialog(win):
    win.open_system_dialog()
    dlg = win.system_dialog
    assert dlg.isVisible()
    dlg.ap_value.setValue(20.0)
    dlg.fields.setRowCount(0)
    from moptics.gui.system_dialog import _set_rows
    _set_rows(dlg.fields, [(0.0, 1.0), (2.0, 1.0)])
    rev = win.doc.revision
    assert dlg.apply()
    assert win.doc.system.aperture_value == 20.0
    assert win.doc.system.fields == [(0.0, 1.0), (2.0, 1.0)]
    # ein Rückgängig-Schritt für alles
    assert win.doc.revision == rev + 1
    assert wait_for_result(win)
    assert len(win.result.spot.fields) == 2
    win.undo()
    assert win.doc.system.aperture_value == 10.0
    assert len(win.doc.system.fields) == 1
    dlg.close()


def test_paraxial_fokussieren(win):
    doc = LensDocument("ohne Lösung", SystemData(), [
        SurfaceRow("s0", thickness=Cell(math.inf)),
        SurfaceRow("s1", radius=Cell(100.0), thickness=Cell(5.0),
                   glass=Cell("N-BK7"), is_stop=True),
        SurfaceRow("s2", radius=Cell(-100.0), thickness=Cell(50.0)),
        SurfaceRow("s3"),
    ])
    win.set_document(doc)
    assert wait_for_result(win)
    rms_vorher = win.result.spot.fields[0].rms
    win.focus_paraxial()
    assert win.doc.row("s2").thickness.solve is not None
    assert wait_for_result(win)
    assert win.result.spot.fields[0].rms < rms_vorher
    win.undo()
    assert win.doc.row("s2").thickness.solve is None


def test_speichern_und_oeffnen(win, tmp_path):
    _edit(win, 1, "radius", "77")
    path = str(tmp_path / "linse")
    assert win.save_as(path)
    assert win.path.endswith(fileio.SUFFIX)
    assert "*" not in win.windowTitle()
    win.set_document(templates.empty())
    win.open(win_path := path + fileio.SUFFIX)
    assert win.path == win_path
    assert win.doc.row("s1").radius.value == 77.0
    assert wait_for_result(win)


def test_beispiele_achromat_und_bertele(win):
    for make, f in ((achromat, None), (bertele, 100.0)):
        win.set_document(make())
        assert wait_for_result(win)
        r = win.result
        assert r.model.ok
        if f is not None:
            assert r.model.characteristics.f_prime == pytest.approx(
                f, rel=2e-3)
        html = characteristics_html(r)
        assert "Bildseitige Brennweite" in html
        for d in win.docks:
            if hasattr(d, "redraw"):
                d.redraw()


def test_afokal_anzeige(win):
    doc = LensDocument("Kepler", SystemData(aperture_value=20.0), [
        SurfaceRow("s0", thickness=Cell(math.inf)),
        SurfaceRow("s1", kind="PARAXIAL", focal_length=Cell(100.0),
                   thickness=Cell(125.0), is_stop=True),
        SurfaceRow("s2", kind="PARAXIAL", focal_length=Cell(25.0),
                   thickness=Cell(30.0)),
        SurfaceRow("s3"),
    ])
    win.set_document(doc)
    assert wait_for_result(win)
    assert any("afokal" in i.text for i in win.result.issues)
    win.doc.set_system(afocal=True)
    win.document_changed()
    assert wait_for_result(win)
    assert win.lbl_f.text().startswith("afokal")
    assert win.result.spot.unit == "mrad"
    html = characteristics_html(win.result)
    assert "afokal" in html.lower()
    # Spalte heißt bei dünnen Linsen f′
    assert win.table_model.column_key(
        win.table_model.index(1, COL["radius"])) == "focal_length"


def test_rechner_verwirft_alte_ergebnisse(qtbot):
    calc = Calculator()
    got = []
    calc.finished.connect(got.append)
    doc = templates.lens_and_image()
    calc.submit(doc)
    doc.set_value("s1", "radius", 90.0)
    calc.submit(doc)                    # wartet
    doc.set_value("s1", "radius", 80.0)
    calc.submit(doc)                    # ersetzt den wartenden Auftrag
    qtbot.waitUntil(lambda: not calc.busy and bool(got), timeout=30000)
    qtbot.waitUntil(lambda: got[-1].revision == doc.revision,
                    timeout=30000)
    revs = [r.revision for r in got]
    assert revs == sorted(revs)
    assert len(got) <= 2
    # Ergebnis eines alten Dokuments nach reset wird verworfen
    calc.submit(doc)
    calc.reset()
    calc.wait()
    qtbot.wait(50)
    assert got[-1].revision == doc.revision


def test_snapshot_unabhaengig():
    doc = templates.lens_and_image()
    snap = snapshot(doc)
    doc.set_value("s1", "radius", 50.0)
    assert snap.row("s1").radius.value == 100.0
    assert snap.revision == doc.revision - 1


def test_zahlformat():
    assert fmt(1234.5, 1, "mm") == "1234,5 mm"
    assert fmt(math.inf, 2) == "∞"
    assert fmt(None) == "–"


def test_bildschirmfotos(tmp_path):
    from moptics.gui.app import screenshots
    paths = screenshots(str(tmp_path), examples=("Achromat",),
                        size=(1200, 800))
    assert len(paths) == 9
    for p in paths:
        assert os.path.getsize(p) > 5000


# --- Werkzeuge und Fenster aus dem Paket „sofort“ --------------------------
needs_kern = pytest.mark.skipif(not kern_k3(),
                                reason="Kern K3 nicht gebaut")


def test_neue_fenster_zeigen_ergebnis(win):
    win.set_document(achromat())
    assert wait_for_result(win)
    for d in (win.aberr_dock, win.ray_dock, win.report_dock):
        d.show()
        d.raise_()
    win.aberr_dock.redraw()
    assert win.result.curves is not None and win.result.focal is not None
    win.ray_dock.recompute()
    assert win.ray_dock.table.rowCount() == len(win.doc.rows)
    assert "ok" in win.ray_dock.status.text()
    win.ray_dock.inputs["py"].setValue(0.5)
    assert win.ray_dock.ray.py == 0.5
    text = win.report_dock.text()
    assert "Prüfung" in text and "Flächen" in text and "B1" in text


@needs_kern
def test_quick_focus_knopf(win):
    win.set_document(achromat())
    assert wait_for_result(win)
    rms = win.result.spot.fields[0].rms
    win.action_quick.trigger()
    assert "Quick Focus" in win.doc.undo_label
    assert wait_for_result(win)
    assert win.result.spot.fields[0].rms < rms


@needs_kern
def test_optimieren_dialog(win, qtbot):
    win.set_document(achromat())
    for rid in ("s1", "s2", "s3"):
        win.doc.toggle_variable(rid, "radius")
    win.open_optimize()
    dlg = win.optimize_dialog
    assert dlg.vars.rowCount() == 3
    dlg.add_operand("efl", 250.0, 1.0)
    dlg.start(False)
    qtbot.waitUntil(lambda: dlg._thread is None, timeout=30000)
    assert dlg.last is not None and dlg.last.merit < dlg.last.merit_start
    assert win.doc.undo_label == "Optimierung"
    assert wait_for_result(win)
    assert win.result.model.characteristics.f_prime == pytest.approx(
        250.0, rel=1e-3)
    win.undo()
    assert win.doc.row("s1").radius.value == pytest.approx(237.9819)
    # Hammer
    dlg.starts.setValue(4)
    dlg.start(True)
    qtbot.waitUntil(lambda: dlg._thread is None, timeout=60000)
    assert win.doc.undo_label == "Hammer"
    dlg.close()


def test_schieberegler(win):
    win.table.setCurrentIndex(win.table_model.index(1, COL["radius"]))
    win.open_slider()
    sl = win.slider_dialog
    assert sl is not None
    n_undo = len(win.doc._undo)
    sl._press()
    for pos in (100, 300, 700):
        sl.slider.setValue(pos)
    sl._release()
    assert len(win.doc._undo) == n_undo + 1
    assert win.doc.row("s1").radius.value == pytest.approx(sl._x(700))
    assert wait_for_result(win)
    win.undo()
    assert win.doc.row("s1").radius.value == 100.0
    sl.close()
    # Zelle mit Lösung M taugt nicht
    win.table.setCurrentIndex(win.table_model.index(2, COL["thickness"]))
    win.slider_dialog = None
    win.open_slider()
    assert win.slider_dialog is None


def test_glaskarte_dialog(win):
    win.open_glass_map()
    dlg = win.glass_dialog
    assert len(dlg.points) > 100
    assert dlg.selected == "N-BK7"
    dlg.select("F2")
    assert "F2" in dlg.info.text()
    dlg.close()


def test_loesungen_f_und_e_im_editor(win):
    from moptics.design.document import EdgeThickness, FNumber
    win.doc.set_solve("s2", "radius", FNumber(5.0))
    win.doc.set_solve("s1", "thickness", EdgeThickness(2.0, 5.0))
    win.table_model.refresh()
    win.document_changed()
    assert wait_for_result(win)
    assert win.table_model.data(
        win.table_model.index(2, COL["radius"])).endswith("F")
    assert win.table_model.data(
        win.table_model.index(1, COL["thickness"])).endswith("E")
    assert win.result.model.characteristics.f_number == pytest.approx(
        5.0, rel=1e-6)


def test_aperturtyp_na_im_dialog(win):
    doc = LensDocument("endlich", SystemData(field_type="HEIGHT",
                                             fields=[(0.0, 1.0)]), [
        SurfaceRow("s0", thickness=Cell(200.0)),
        SurfaceRow("s1", radius=Cell(100.0), thickness=Cell(5.0),
                   glass=Cell("N-BK7"), is_stop=True),
        SurfaceRow("s2", radius=Cell(-100.0), thickness=Cell(200.0)),
        SurfaceRow("s3"),
    ])
    win.set_document(doc)
    win.open_system_dialog()
    dlg = win.system_dialog
    dlg.ap_type.setCurrentIndex(3)                 # NA
    dlg.ap_value.setValue(0.02)
    assert dlg.apply()
    assert wait_for_result(win)
    assert win.result.model.characteristics.d_ep == pytest.approx(8.0,
                                                                 rel=1e-3)
    dlg.close()


# --- Spiegel und Koordinatentransformationen ------------------------------
def test_cb_und_spiegel_im_editor(win):
    from moptics.design.examples import fold_mirror
    win.set_document(fold_mirror())
    assert wait_for_result(win)
    m = win.table_model
    rows = win.doc.rows
    cb = next(i for i, r in enumerate(rows) if r.kind == "COORDBRK")
    mi = next(i for i, r in enumerate(rows) if r.is_mirror)
    assert "Coord. Break" in m.data(m.index(cb, COL["kind"]))
    assert m.data(m.index(cb, COL["glass"])) == "–"
    assert m.data(m.index(mi, COL["glass"])) == "MIRROR"
    # Kippspalten nur beim CB editierbar, Glas beim CB nicht
    assert m.flags(m.index(cb, COL["tilt_x"])) & Qt.ItemIsEditable
    assert not m.flags(m.index(mi, COL["tilt_x"])) & Qt.ItemIsEditable
    assert not m.flags(m.index(cb, COL["glass"])) & Qt.ItemIsEditable
    assert _edit(win, cb, "order", "1")
    assert rows[cb].order == 1
    assert _edit(win, cb, "tilt_x", "40")
    assert wait_for_result(win)
    assert win.result.model.ok
    win.doc.undo()
    win.doc.undo()
    assert win.doc.rows[cb].order == 0


def test_flaechendialog_tilt_decenter(qtbot):
    from moptics.design.document import SurfaceTilt
    from moptics.gui.geometry_dialogs import SurfaceDialog
    doc = achromat()
    dlg = SurfaceDialog(doc, doc.rows[2].id)
    qtbot.addWidget(dlg)
    assert dlg.tilt() is None
    dlg.before.dy.setValue(1.5)
    dlg.mode.setCurrentIndex(2)                   # Umkehrung
    assert dlg.source.isEnabled() and not dlg.after.isEnabled()
    t = dlg.tilt()
    assert isinstance(t, SurfaceTilt)
    assert t.before.decenter_y == 1.5 and t.after_mode == "REVERSE"
    dlg._reset()
    assert dlg.tilt() is None


def test_werkzeug_faltspiegel_im_fenster(win, monkeypatch):
    from PySide6.QtWidgets import QDialog
    monkeypatch.setattr(QDialog, "exec", lambda self: 1)
    doc = templates.lens_and_image()
    doc.set_solve("s2", "thickness", None)
    doc.set_value("s2", "thickness", 50.0)
    doc.insert_row(3, comment="Falte", thickness=40.0, semi_diameter=10.0)
    doc.clear_history()
    win.set_document(doc)
    assert wait_for_result(win)
    n = len(win.doc.rows)
    win.table.setCurrentIndex(win.table_model.index(3, 0))
    win.add_fold_mirror()
    assert len(win.doc.rows) == n + 2
    assert any(r.is_mirror for r in win.doc.rows)
    assert wait_for_result(win)
    assert win.result.model.ok
    # verkippen und umkehren über das Menü laufen ohne Ausnahme durch
    win.doc.undo()
    from moptics.gui import geometry_dialogs as gd
    ids = (win.doc.rows[1].id, win.doc.rows[2].id)
    monkeypatch.setattr(gd.ReverseDialog, "values", lambda self: ids)
    r1 = float(win.doc.rows[1].radius.value)
    win.reverse_elements()
    assert float(win.doc.rows[2].radius.value) == -r1


def test_layout_schnitte_und_3d(win):
    from moptics.design.examples import newton
    from moptics.gui.views3d import figure
    win.set_document(newton())
    assert wait_for_result(win)
    assert win.layout3d_dock in win.docks
    for k in (0, 1):
        win.layout_dock.plane.setCurrentIndex(k)
        win.layout_dock.redraw()
    pytest.importorskip("plotly")
    fig = figure(win.result)
    kinds = {t.type for t in fig.data}
    assert {"mesh3d", "scatter3d"} <= kinds
    # CBs werden nicht gezeichnet: Netze nur für echte Flächen
    meshes = [t for t in fig.data if t.type == "mesh3d"]
    assert len(meshes) == sum(1 for r in win.doc.rows
                              if r.kind != "COORDBRK")
