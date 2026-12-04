"""3D-Ansicht des Designers: Szene (ohne Qt) und Fenster (PyVista)."""

import math
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(
        os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from moptics import kern  # noqa: E402
from moptics.design import analyses, examples, scene3d  # noqa: E402
from moptics.design.document import (  # noqa: E402
    Cell, LensDocument, SurfaceRow, SystemData,
)

NUMPY = analyses.Settings(extras=False, engine="numpy")
pytestmark = pytest.mark.filterwarnings(
    "ignore:constrained_layout not applied")


def hubble() -> LensDocument:
    """Hubble als Ritchey-Chrétien in Zemax-Schreibweise (Dicken hinter M1
    negativ, ohne fold): rechnet nur der Kern mit K7."""
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="M1", radius=Cell(-11040.0),
                   conic=Cell(-1.002), thickness=Cell(-4906.0),
                   glass=Cell("MIRROR"), semi_diameter=1200.0, is_stop=True),
        SurfaceRow("s2", comment="M2", radius=Cell(-1358.0),
                   conic=Cell(-1.497), thickness=Cell(6412.8),
                   glass=Cell("MIRROR"), semi_diameter=141.0),
        SurfaceRow("s3", comment="Bild", radius=Cell(-631.0)),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=2400.0,
                    fields=[(0.0, 1.0), (0.05, 1.0), (0.1, 1.0)],
                    object_reference=1000.0)
    return LensDocument("Hubble (Ritchey-Chrétien)", sd, rows)


def _compute(doc):
    # Gitter und ABCD rechnet nur der Kern (K9a)
    if any(r.kind in ("GRATING", "ABCD") for r in doc.rows):
        return analyses.compute(doc, analyses.Settings(extras=False))
    return analyses.compute(doc, NUMPY)


# ---------------------------------------------------------------------------
# Szene ohne Qt
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("pattern, n, count", [
    ("y", 7, 7), ("x", 5, 5), ("xy", 5, 10), ("ring", 8, 8),
    ("grid", 5, 13)])
def test_pupillenmuster(pattern, n, count):
    px, py = scene3d.pupil_pattern(pattern, n)
    assert len(px) == len(py) == count
    assert np.all(px ** 2 + py ** 2 <= 1 + 1e-12)


@pytest.mark.parametrize("name", list(examples.EXAMPLES))
def test_szene_beispiele(name):
    doc = examples.EXAMPLES[name]()
    r = _compute(doc)
    assert r.model.ok and r.layout is not None
    sc = scene3d.build_scene(r, scene3d.Scene3DSettings(pattern="xy"))
    real = [i for i, row in enumerate(doc.rows)
            if row.kind != "COORDBRK" and not (i == 0 and r.model.infinite)]
    assert [s.index for s in sc.surfaces] == real
    assert sum(len(b.paths) for b in sc.rays) > 0
    n_fields = len(doc.system.fields)
    n_wl = len(r.model.wavelengths)
    assert len(sc.rays) == n_fields * n_wl
    for s in sc.surfaces:
        g = scene3d.surface_grid(s, 4, 16)
        assert g.shape == (4, 17, 3) and np.all(np.isfinite(g))
        # Raster liegt um den Scheitel herum
        assert np.linalg.norm(g[0, 0] - s.to_global(np.array(
            [s.center[0], s.center[1], s.sag(np.array([s.center[0]]),
                                             np.array([s.center[1]]))[0]])
        )) < 1e-9
    for b in sc.bodies:
        for part in scene3d.body_parts(sc, b):
            assert part.ndim == 3 and np.all(np.isfinite(part))


def test_linsenkoerper_achromat():
    r = _compute(examples.achromat())
    sc = scene3d.build_scene(r)
    # Kittglied: Linse 1 (S1–S2), Linse 2 (S3–S4)? Achromat aus zwei
    # Linsen: zwei Körper, keine Spiegel
    assert len(sc.bodies) == 2
    assert all(b.back is not None for b in sc.bodies)
    assert not any(s.mirror for s in sc.surfaces)


def test_faltspiegel_lage():
    r = _compute(examples.fold_mirror())
    sc = scene3d.build_scene(r)
    img = sc.surfaces[-1]
    mirror = next(s for s in sc.surfaces if s.mirror)
    # 90° gefaltet: Bild liegt quer zur ursprünglichen Achse
    d = img.o - mirror.o
    assert abs(d[2]) < 1e-6 * np.linalg.norm(d) + 1e-6
    assert np.linalg.norm(d[:2]) > 10.0
    # Spiegel hat einen Träger, der Strahl endet in der Bildfläche
    assert any(b.back is None for b in sc.bodies)
    end = sc.rays[0].paths[len(sc.rays[0].paths) // 2][-1]
    loc = (end - img.o) @ img.R
    assert abs(loc[2]) < 1e-6


def test_off_axis_parabol_zone():
    r = _compute(examples.off_axis_parabola())
    sc = scene3d.build_scene(r)
    m = next(s for s in sc.surfaces if s.mirror)
    assert m.center[1] > 50.0            # genutzte Zone außerhalb der Achse
    assert m.radius < 50.0


def test_auswahl_feld_wellenlaenge_flaechen():
    r = _compute(examples.bertele())
    st = scene3d.Scene3DSettings(first=3, last=8, field=1, wave=0,
                                 n_rays=3, pattern="ring")
    sc = scene3d.build_scene(r, st)
    assert [b.field_index for b in sc.rays] == [1]
    assert [b.wave_index for b in sc.rays] == [0]
    assert min(s.index for s in sc.surfaces) == 3
    assert max(s.index for s in sc.surfaces) == 8
    for p in sc.rays[0].paths:
        assert len(p) <= 6


def test_vignettierte_ausblenden():
    r = _compute(examples.bertele())
    base = dict(pattern="y", n_rays=21, field=4)
    alle = scene3d.build_scene(r, scene3d.Scene3DSettings(**base))
    ohne = scene3d.build_scene(r, scene3d.Scene3DSettings(
        delete_vignetted=True, **base))
    assert sum(map(len, (b.paths for b in ohne.rays))) <= \
        sum(map(len, (b.paths for b in alle.rays)))


class _FakeSource:
    """Ersatz-Strahlquelle: zeigt, dass die Szene nur die Schnittstelle
    RaySource braucht (später der Kern mit K7)."""

    def __init__(self, n_surf):
        self.n_surf = n_surf
        self.fields = (0.0,)

    def paths(self, i_field, i_wave, px, py):
        n = len(px)
        h = np.zeros((self.n_surf, n, 3))
        h[:, :, 2] = np.arange(self.n_surf)[:, None]
        h[:, :, 1] = py[None, :]
        return h, np.full(n, self.n_surf - 1), np.ones(n, bool)


def test_strahlquelle_austauschbar():
    r = _compute(examples.achromat())
    n = len(r.model.system)
    sc = scene3d.build_scene(r, scene3d.Scene3DSettings(n_rays=4, wave=0),
                             source=_FakeSource(n))
    assert len(sc.rays) == 1 and len(sc.rays[0].paths) == 4
    assert sc.rays[0].paths[0][-1][2] == n - 1


def test_hubble():
    doc = hubble()
    if not analyses.kern_k7():
        pytest.skip("Hubble in Zemax-Schreibweise rechnet nur der Kern (K7)")
    r = analyses.compute(doc, analyses.Settings(extras=False))
    sc = scene3d.build_scene(r, scene3d.Scene3DSettings(pattern="ring"))
    assert sum(s.mirror for s in sc.surfaces) == 2


# ---------------------------------------------------------------------------
# Zeichnen und Fenster (PyVista)
# ---------------------------------------------------------------------------
def test_scene_items_ohne_pyvista():
    pytest.importorskip("PySide6")
    from moptics.gui.views3d import ViewOptions, scene_items
    r = _compute(examples.newton())
    sc = scene3d.build_scene(r)
    items = scene_items(sc, ViewOptions())
    kinds = {k for k, *_ in items}
    assert {"face", "part", "edge", "rays"} <= kinds
    mirror_faces = [st for k, _, st, _ in items if k == "face"
                    and st["opacity"] == 1.0]
    assert len(mirror_faces) == 2            # Haupt- und Fangspiegel
    wire = scene_items(sc, ViewOptions(mode="wire", edges=False))
    assert any(k == "edge" for k, *_ in wire)
    by_wave = scene_items(sc, ViewOptions(color_by="wave"))
    colors = [st["color"] for k, _, st, _ in by_wave if k == "rays"]
    assert colors and all(len(c) == 3 for c in colors)


def test_render_png(tmp_path):
    pytest.importorskip("pyvista")
    from moptics.gui.views3d import ViewOptions, render_png
    r = _compute(examples.fold_mirror())
    sc = scene3d.build_scene(r)
    for mode in ("shaded", "wire"):
        p = render_png(sc, str(tmp_path / f"f_{mode}.png"),
                       ViewOptions(mode=mode), size=(300, 200))
        assert os.path.getsize(p) > 1000


@pytest.fixture
def win3d(qtbot):
    pytest.importorskip("PySide6")
    pytest.importorskip("pytestqt")
    from moptics.gui import views3d
    if not views3d.available():
        pytest.skip("PyVista fehlt")
    from moptics.gui.app import wait_for_result
    from moptics.gui.main_window import MainWindow
    from moptics.gui.worker import Calculator
    _ = Calculator
    w = MainWindow(examples.achromat())
    w.ask = lambda: True
    qtbot.addWidget(w)
    w.show()
    assert wait_for_result(w)
    yield w
    w.calc.wait()
    w.layout3d_dock.shutdown()


@pytest.fixture(autouse=True)
def _ohne_alten_kern(monkeypatch):
    """Der gebaute Kern ist älter als die Python-Seite (K7 nicht gebaut):
    dann ohne Kern rechnen wie der Designer im langsamen Modus."""
    if kern.available():
        r = analyses.compute(examples.achromat(),
                             analyses.Settings(extras=False))
        if any("unexpected keyword" in str(i) for i in r.issues):
            monkeypatch.setattr(kern, "_kern", None)


def test_fenster_zeichnet_und_folgt_aenderungen(win3d, tmp_path):
    from moptics.gui.app import wait_for_result
    d = win3d.layout3d_dock
    d.show()
    d.raise_()
    d.redraw()
    assert d.canvas is not None and d.scene is not None
    assert d.cb_field.count() == 1 + len(win3d.doc.system.fields)
    n0 = sum(len(b.paths) for b in d.scene.rays)
    # Einstellungen: Raster, Drahtmodell, Wellenlänge 1
    d.cb_pattern.setCurrentIndex(d.cb_pattern.findData("grid"))
    d.cb_mode.setCurrentIndex(d.cb_mode.findData("wire"))
    d.cb_wave.setCurrentIndex(1)
    d.redraw()
    assert d.scene.settings.pattern == "grid"
    assert all(b.wave_index == 0 for b in d.scene.rays)
    assert sum(len(b.paths) for b in d.scene.rays) != n0
    for k in ("x", "y", "z", "iso"):
        d.set_view(k)
    p = d.export_png(str(tmp_path / "a.png"))
    assert p and os.path.getsize(p) > 1000
    # Änderung im Lens Data Editor: neues Ergebnis, neue Szene
    old = d.scene
    win3d.doc.set_value(win3d.doc.rows[2].id, "thickness", 10.0)
    win3d.document_changed()
    assert wait_for_result(win3d)
    d.redraw()
    assert d.scene is not old
    # Wechsel auf ein gefaltetes System
    win3d.set_document(examples.newton())
    assert wait_for_result(win3d)
    d.redraw()
    assert sum(s.mirror for s in d.scene.surfaces) == 2


def test_menuepunkt_grau_ohne_pyvista(qtbot, monkeypatch):
    pytest.importorskip("pytestqt")
    from moptics.design import templates
    from moptics.gui import views3d
    from moptics.gui.main_window import MainWindow
    monkeypatch.setattr(views3d, "_AVAILABLE", False)
    w = MainWindow(templates.lens_and_image(), auto=False)
    w.ask = lambda: True
    qtbot.addWidget(w)
    a = w.layout3d_dock.toggleViewAction()
    assert not a.isEnabled()
    assert "PyVista" in a.toolTip()
    w.calc.wait()


# ---------------------------------------------------------------------------
# Flächenapertur und Prisma
# ---------------------------------------------------------------------------
def _prisma(eps1=49.25, rect_ap=True):
    from moptics.design.aperture import rect
    k = 30.0
    rows = [
        SurfaceRow("s0", comment="Laser", thickness=Cell(50.0)),
        SurfaceRow("s1", comment="Blende", thickness=Cell(20.0),
                   is_stop=True),
        SurfaceRow("s2", kind="COORDBRK", tilt_x=Cell(eps1)),
        SurfaceRow("s3", comment="Fläche 1", glass=Cell("N-BK7")),
        SurfaceRow("s4", kind="COORDBRK", decenter_y=Cell(k / 2),
                   tilt_x=Cell(-60.0)),
        SurfaceRow("s5", comment="Fläche 2", thickness=Cell(300.0)),
        SurfaceRow("s6", comment="Schirm"),
    ]
    if rect_ap:
        rows[3].aperture = rect(k / 2, k / 2)
        rows[5].aperture = rect(k / 2, k / 2, decenter_y=-k / 2)
    else:
        rows[3].semi_diameter = k / 2
        rows[5].semi_diameter = k
    sd = SystemData(aperture_type="EPD", aperture_value=0.75,
                    field_type="HEIGHT", fields=[(0.0, 1.0)],
                    wavelengths=[(0.6328, 1.0)])
    return LensDocument("Prisma", sd, rows)


def test_apertur_rand_und_inhalt():
    from moptics.design.aperture import SurfaceAperture, circle, rect
    r = rect(3.0, 2.0, decenter_y=-2.0)
    xy = r.outline(np.array([0.0, 0.125, 0.25, 0.375, 0.5, 0.875]))
    assert np.allclose(xy, [[3, -2], [3, 0], [0, 0], [-3, 0], [-3, -2],
                            [3, -4]])
    assert r.contains(0.0, -3.9) and not r.contains(0.0, 0.5)
    assert r.extent_y() == (-4.0, 0.0)
    ring = circle(5.0, 2.0)
    assert ring.is_ring and not ring.contains(0, 1) and ring.contains(0, 3)
    e = SurfaceAperture("ELLIPSE", x_half=4.0, y_half=1.0)
    assert e.contains(3.9, 0) and not e.contains(0, 1.1)
    assert e.optics_aperture()[1] == "approx"
    assert circle(5.0).optics_aperture()[1] is None
    for bad in (SurfaceAperture("CIRCULAR", r_min=3, r_max=2),
                SurfaceAperture("RECT", x_half=0.0),
                SurfaceAperture("OVAL")):
        with pytest.raises(ValueError):
            bad.validate()
    for ap in (r, ring, e):
        assert SurfaceAperture.from_dict(ap.to_dict()) == ap


def test_apertur_datei_und_rueckgaengig():
    from moptics.design import fileio
    from moptics.design.aperture import rect
    doc = _prisma()
    doc2 = fileio.loads(fileio.dumps(doc))
    assert doc2.rows[5].aperture == doc.rows[5].aperture
    assert doc2.rows[1].aperture is None
    # alte Dateien ohne „aperture“ laden unverändert
    assert "aperture" not in fileio.to_dict(examples.achromat())["rows"][1]
    doc.set_aperture("s3", rect(10.0, 10.0))
    assert doc.rows[3].aperture.x_half == 10.0
    doc.undo()
    assert doc.rows[3].aperture.x_half == 15.0
    with pytest.raises(ValueError):
        doc.set_aperture("s3", rect(-1.0, 1.0))


def test_apertur_beschneidet():
    from moptics.design.aperture import rect
    doc = examples.achromat()
    r0 = _compute(doc)
    lost0 = sum(int((~rp.ok).sum()) for rp in r0.layout.rays)
    i = next(k for k, row in enumerate(doc.rows) if row.is_stop)
    doc.rows[i].aperture = rect(20.0, 2.0)     # schmaler Schlitz
    r = _compute(doc)
    lost = sum(int((~rp.ok).sum()) for rp in r.layout.rays)
    assert lost > lost0


def test_prisma_koerper():
    r = analyses.compute(_prisma(), analyses.Settings(extras=False))
    assert r.model.ok
    sc = scene3d.build_scene(r, scene3d.Scene3DSettings(last=5))
    body = next(b for b in sc.bodies if b.back is not None)
    parts = scene3d.body_parts(sc, body)
    assert len(parts) == 1                     # Rand als Polyeder
    pts = parts[0].reshape(-1, 3)
    f1 = sc.surfaces[body.front]
    loc = (pts - f1.o) @ f1.R
    assert np.isclose(loc[:, 0].min(), -15) and np.isclose(
        loc[:, 0].max(), 15)
    # Ecken des gleichseitigen Dreiecks (Kante 30 mm) im System von
    # Fläche 1: Basisecke, Kante, dritte Ecke 26 mm dahinter
    yz = {tuple(p) for p in np.round(loc[:, 1:], 6)}
    for c in ((-15.0, 0.0), (15.0, 0.0), (0.0, round(15 * 3 ** 0.5, 6))):
        assert c in yz, c
    assert all(len(p) >= 3 for b in sc.rays for p in b.paths)


def test_prisma_alt_kein_verdrehter_koerper():
    """Zwei Kreise, gegeneinander um 60° gekippt: kein Körper, nur
    Flächen."""
    r = analyses.compute(_prisma(rect_ap=False),
                         analyses.Settings(extras=False))
    sc = scene3d.build_scene(r, scene3d.Scene3DSettings(last=5))
    body = next(b for b in sc.bodies if b.back is not None)
    assert scene3d.body_parts(sc, body) == []


def test_layout_2d_prisma():
    r = analyses.compute(_prisma(), analyses.Settings(extras=False))
    shapes = {s.index: s for s in r.layout.surfaces}
    s3, s5 = shapes[3], shapes[5]
    # Profile treffen sich an der Kante, Basis 30 mm lang
    assert np.allclose(s3.yz[-1], s5.yz[-1], atol=1e-9)
    assert np.isclose(np.linalg.norm(s3.yz[0] - s5.yz[0]), 30.0)
