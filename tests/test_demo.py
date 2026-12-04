"""Öffentliche Demo (moptics._profil.PROFIL = "demo"): höchstens 6 Flächen,
größere Systeme nur als Tabelle (nicht rechnen, ändern, speichern). Seit
4.12.2026 sitzt die Grenze auch im Rust-Kern (Tests unten, nur mit dem
Demo-Kern)."""

import copy
import importlib.util
import math
import os
from pathlib import Path

import pytest

from moptics import _profil
from moptics.design import analyses, fileio, i18n, lens_tools, templates
from moptics.design.assistant.tasks import build
from moptics.design.document import (
    LensDocument, SurfaceRow, max_surfaces,
)
from moptics.design.examples import EXAMPLES, bertele

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(_profil, "PROFIL", "demo")
    yield _profil.DEMO_MAX_SURFACES


def _grow(doc, n):
    """Fläche um Fläche vor IMA einfügen, bis ``n`` Flächen da sind."""
    while doc.surface_count < n:
        doc.insert_row(len(doc.rows) - 1, thickness=5.0)


# --- Dokumentmodell ---------------------------------------------------------
def test_alpha_ohne_grenze():
    assert _profil.PROFIL == "alpha"         # conftest: voller Umfang
    assert max_surfaces() is None
    doc = templates.lens_and_image()
    _grow(doc, 12)
    assert doc.can_add_surface and not doc.read_only
    assert not bertele().read_only


def test_demo_grenze_beim_einfuegen(demo):
    assert max_surfaces() == demo == 6
    doc = templates.lens_and_image()
    assert doc.surface_count == 2 and doc.can_add_surface
    _grow(doc, 6)
    assert not doc.can_add_surface and not doc.read_only
    n, rev = len(doc.rows), doc.revision
    with pytest.raises(ValueError) as e:
        doc.insert_row(2)
    assert e.value.args[0].key == "demo.limit"
    assert len(doc.rows) == n and doc.revision == rev
    # ändern geht weiter, löschen und wieder einfügen auch
    doc.set_value(1, "thickness", 4.0)
    doc.delete_row(2)
    doc.insert_row(2)
    assert doc.surface_count == 6


def test_demo_coordinate_breaks_zaehlen(demo):
    doc = templates.lens_and_image()
    _grow(doc, 5)
    doc.insert_row(2, kind="COORDBRK")
    assert doc.surface_count == 6
    with pytest.raises(ValueError):
        doc.insert_row(2, kind="COORDBRK")


def test_demo_werkzeug_faltspiegel_ueber_grenze(demo):
    """Werkzeuge, die mehrere Zeilen einfügen, scheitern als Ganzes."""
    doc = templates.lens_and_image()
    _grow(doc, 5)
    before = copy.deepcopy(doc.rows)
    with pytest.raises(ValueError) as e:
        lens_tools.add_fold_mirror(doc, doc.rows[-2].id, 90.0, "X")
    assert e.value.args[0].key == "demo.limit"
    assert doc.rows == before


def test_demo_grosses_beispiel_nur_lesen(demo, tmp_path):
    doc = bertele()
    assert doc.surface_count == 14 and doc.read_only
    assert not doc.can_add_surface
    # rechnen nein: Modell ohne System, Meldung als Fehler
    r = analyses.compute(doc, analyses.Settings())
    assert not r.model.ok and r.spot is None
    assert str(doc.read_only_message()) in [str(i.text) for i in r.issues]
    # ändern nein, nichts bleibt hängen
    rows = copy.deepcopy(doc.rows)
    for change in (lambda: doc.set_value(1, "thickness", 9.0),
                   lambda: doc.set_comment(1, "x"),
                   lambda: doc.insert_row(1),
                   lambda: doc.delete_row(1),
                   lambda: doc.set_system(aperture_value=1.0),
                   lambda: doc.set_title("x"),
                   doc.begin_live,
                   doc.focus_paraxial):
        with pytest.raises(ValueError) as e:
            change()
        assert e.value.args[0].key == "demo.read_only"
    with pytest.raises(ValueError):
        with doc.group("x"):
            pass
    assert doc.rows == rows
    # speichern nein
    p = tmp_path / "b.mdesign"
    with pytest.raises(ValueError) as e:
        fileio.save(doc, p)
    assert e.value.args[0].key == "demo.save"
    assert not p.exists()


def test_demo_datei_mit_mehr_flaechen_oeffnet_nur_lesend(demo, tmp_path,
                                                        monkeypatch):
    p = tmp_path / "gross.mdesign"
    monkeypatch.setattr(_profil, "PROFIL", "alpha")
    doc = templates.lens_and_image()
    _grow(doc, 7)
    fileio.save(doc, p)
    monkeypatch.setattr(_profil, "PROFIL", "demo")
    doc = fileio.load(p)
    assert doc.read_only and doc.surface_count == 7
    small = tmp_path / "klein.mdesign"
    fileio.save(templates.lens_and_image(), small)
    assert not fileio.load(small).read_only


def test_demo_kopie_zum_rechnen(demo):
    """Die Universalkurve rechnet auf Kopien mit direkten Zellwerten: bei
    kleinen Systemen geht das, Kopien gesperrter Systeme rechnen nicht."""
    from moptics.design.examples import achromat
    work = copy.deepcopy(achromat())
    work.row(1).thickness.value = 1.0
    work.revision += 1
    assert analyses.compute(work, analyses.Settings()).model.ok
    big = copy.deepcopy(bertele())
    assert not analyses.compute(big, analyses.Settings()).model.ok


def test_demo_beispiele(demo):
    for name, fn in EXAMPLES.items():
        doc = fn()
        assert doc.read_only == (doc.surface_count > 6), name


def test_demo_assistent_legt_keine_grossen_systeme_an(demo, monkeypatch):
    assert build("kepler", {"lenses": "real"}).surface_count == 6
    monkeypatch.setattr(_profil, "DEMO_MAX_SURFACES", 3)
    with pytest.raises(ValueError) as e:
        build("kepler", {"lenses": "real"})
    assert "3" in str(e.value)


def test_demo_meldungen_de_en(demo):
    doc = bertele()
    m = doc.read_only_message()
    try:
        assert "Nur lesen" in i18n.render(m, "de")
        assert "14" in i18n.render(m, "de")
        assert "Read only" in i18n.render(m, "en")
        for key in ("demo.limit", "demo.read_only", "demo.save"):
            for lang in ("de", "en"):
                text = i18n.text(key, lang, n=6, count=14)
                assert "6" in text and key not in text
    finally:
        i18n.set_language("de")


# --- Export -----------------------------------------------------------------
def _export_module():
    spec = importlib.util.spec_from_file_location(
        "export_repo", ROOT / "packaging" / "export_repo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(not (ROOT / "packaging" / "demo").is_dir(),
                    reason="nur im Repo Lehre (Vorlagen des Exports)")
def test_profil_demo_setzt_schalter():
    ex = _export_module()
    prof = ex.load_profile("demo")
    src = prof["ersetzen"]["moptics/_profil.py"]
    text = (ROOT / src).read_text(encoding="utf-8")
    ns: dict = {}
    exec(text, ns)
    assert ns["PROFIL"] == "demo" and ns["DEMO_MAX_SURFACES"] == 6
    # sonst gleich der Datei im Paket
    orig = (ROOT / "moptics" / "_profil.py").read_text(encoding="utf-8")
    assert text == orig.replace('PROFIL = "alpha"', 'PROFIL = "demo"')
    assert set(prof["glass"]) == {"SCHOTT.agf", "EYE.agf"}
    assert prof["kern_quelltext"] is False
    assert ex.load_profile("alpha")["ersetzen"] == {}


# --- Oberfläche -------------------------------------------------------------
@pytest.fixture
def gui(qtbot):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    pytest.importorskip("pytestqt")
    from moptics.gui.app import wait_for_result
    from moptics.gui.main_window import MainWindow

    def make(doc):
        w = MainWindow(doc)
        w.ask = lambda: True
        qtbot.addWidget(w)
        w.show()
        assert wait_for_result(w)
        return w
    return make


def test_gui_flaechengrenze(demo, gui):
    from PySide6.QtCore import QCoreApplication, QEvent
    w = gui(templates.lens_and_image())
    assert not w.demo_banner.isVisible()
    for _ in range(10):
        w.table.insert_row()
        # verzögerte Löschungen ausführen: der Hinweis muss stehen bleiben
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        QCoreApplication.processEvents()
    assert w.doc.surface_count == 6
    assert w.table_model.rowCount() == 8
    box = w.demo_box
    assert box is not None and box.isVisible()
    assert "höchstens 6 Flächen" in box.text()
    assert w.action_save.isEnabled()
    box.close()


def test_gui_grosses_system_nur_lesen(demo, gui, tmp_path):
    from PySide6.QtCore import Qt
    w = gui(bertele())
    assert w.result is not None and not w.result.model.ok    # nicht rechnen
    assert w.demo_banner.isVisible()
    assert "14" in w.demo_banner.text()
    assert "(nur lesen)" in w.windowTitle()
    for a in (w.action_save, w.action_save_as, w.action_optimize,
              w.action_slider):
        assert not a.isEnabled()
    m = w.table_model
    for c in range(m.columnCount()):
        assert not m.flags(m.index(1, c)) & Qt.ItemIsEditable
    p = tmp_path / "b.mdesign"
    assert w.save_as(str(p)) is False
    assert not p.exists()
    w.table.setCurrentIndex(m.index(2, 2))
    w.table.insert_row()
    assert w.doc.surface_count == 14
    assert w.demo_box is not None and "Nur lesen" in w.demo_box.text()
    # Wechsel auf ein kleines System hebt die Sperre auf
    w.set_document(templates.lens_and_image())
    assert not w.demo_banner.isVisible() and w.action_save.isEnabled()


def test_gui_assistent_auf_gesperrtem_system(demo, gui):
    w = gui(bertele())
    new = build("achromat")
    w.apply_assistant(new)
    assert not w.doc.read_only and w.doc.surface_count == 3
    assert not w.demo_banner.isVisible()


def test_gui_alpha_ohne_hinweis(gui):
    w = gui(bertele())
    assert not w.doc.read_only and not w.demo_banner.isVisible()
    assert w.action_save.isEnabled()
    assert math.isfinite(w.doc.surface_count)


# --- Grenze im Demo-Kern (Cargo-Feature demo) -------------------------------
from conftest import KERN_DEMO  # noqa: E402

nur_demo_kern = pytest.mark.skipif(
    not KERN_DEMO, reason="nur mit dem Demo-Kern (kern/moptics-py/src/demo.rs)")


def _planes(n):
    """Bibliothekssystem mit n Planflächen zwischen Objekt und Bild, an der
    Python-Sperre des Designers vorbei."""
    from moptics import AIR, OpticalSystem, Plane
    s = OpticalSystem("Platten")
    s.add(Plane(), 0.0, AIR)
    for _ in range(n):
        s.add(Plane(), 5.0, AIR)
    s.add(Plane(), 0.0, AIR)
    return s.compile()


@nur_demo_kern
def test_kern_meldet_demo():
    from moptics import kern
    assert kern._kern.DEMO is True
    assert kern._kern.MAX_SURFACES == 6 and kern._kern.MAX_RAYS == 99
    for name in ("optimize", "global_search", "apply_variables"):
        assert not hasattr(kern._kern._mod, name)


@nur_demo_kern
def test_kern_lehnt_sieben_flaechen_ab():
    from moptics import kern
    kern.to_kern(_planes(6))                     # 6 Flächen: erlaubt
    with pytest.raises(kern.KernError) as e:
        kern.to_kern(_planes(7))
    assert e.value.code == "demo_surfaces"
    assert e.value.values == {"n": 6, "count": 7}
    assert "7" in str(i18n.kern_message(e.value))


@nur_demo_kern
def test_kern_begrenzt_strahlen():
    import numpy as np
    from moptics import kern
    cs = _planes(2)
    p = np.zeros((99, 3))
    d = np.tile([0.0, 0.0, 1.0], (99, 1))
    assert kern.trace(cs, p, d).alive.all()
    with pytest.raises(kern.KernError) as e:
        kern.trace(cs, np.zeros((100, 3)), np.tile([0.0, 0.0, 1.0], (100, 1)))
    assert e.value.code == "demo_rays"
    from moptics.design.build import build as build_model
    from moptics.design.examples import achromat
    la = analyses._Launcher(build_model(achromat(), engine="kern"), True)
    kern.spot(la.ks, la.st, "hexapolar", 5)      # 91 Strahlen
    with pytest.raises(kern.KernError):
        kern.spot(la.ks, la.st, "hexapolar", 6)  # 127 Strahlen
    kern.ray_fan(la.ks, la.st, 49)               # 2 · 49 = 98
    with pytest.raises(kern.KernError):
        kern.ray_fan(la.ks, la.st, 50)


@nur_demo_kern
def test_keine_numpy_durchrechnung():
    import numpy as np
    from moptics import compiled, kern, surfaces
    assert not hasattr(compiled, "_hit_sphere")
    assert not hasattr(surfaces, "refract")
    assert not hasattr(surfaces.Spherical, "intersect")
    with pytest.raises(kern.KernError) as e:
        kern.trace(_planes(1), np.zeros((1, 3)), [[0.0, 0.0, 1.0]],
                   engine="numpy")
    assert e.value.code == "demo_no_kern"


@nur_demo_kern
def test_demo_oberflaeche_haelt_grenzen():
    from moptics.design.analyses import capped_fan, capped_rings, compute
    from moptics.design.document import max_rays, optimization_available
    from moptics.design.examples import achromat
    assert max_rays() == 99 and not optimization_available()
    assert capped_rings(6) == 5 and capped_fan(99) == 49
    assert "Bertele-Objektiv" not in EXAMPLES
    r = compute(achromat())
    assert r.engine == "kern" and r.spot is not None


# --- Marker im Export (packaging/export_repo.py) ----------------------------
@pytest.mark.skipif(not (ROOT / "packaging" / "export_repo.py").is_file(),
                    reason="nur im Repo Lehre")
def test_marker():
    spec = importlib.util.spec_from_file_location(
        "export_repo", ROOT / "packaging" / "export_repo.py")
    er = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(er)
    src = ("a = 1\n"
           "# <alpha>  (nur voll)\n"
           "def f():\n"
           "    return 2\n"
           "# </alpha>\n"
           "    # <demo>\n"
           "    # b = 3\n"
           "    # # Kommentar\n"
           "    # </demo>\n")
    assert er.apply_markers(src) == "a = 1\n    b = 3\n    # Kommentar\n"
    with pytest.raises(ValueError):
        er.apply_markers("# <alpha>\nx = 1\n")
    # die echten Quellen: Marker geschlossen, Demo-Fassung kompiliert
    for p in (ROOT / "moptics").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if "# <alpha>" in text or "# <demo>" in text:
            compile(er.apply_markers(text, p.name), p.name, "exec")
