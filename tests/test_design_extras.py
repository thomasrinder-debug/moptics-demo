"""Zusatzanalysen, Berichte, Optimierung und NA im Designer (ohne Qt)."""

import math

import numpy as np
import pytest

from moptics.design import extras, fileio, reports, templates
from moptics.design import optimize as opt
from moptics.design.analyses import Settings, compute, kern_k3
from moptics.design.build import build
from moptics.design.document import (
    Cell, EdgeThickness, FNumber, LensDocument, SurfaceRow, SystemData,
)
from moptics.design.examples import achromat, bertele

ENGINES = [False] + ([True] if kern_k3() else [])
needs_kern = pytest.mark.skipif(not kern_k3(), reason="Kern K3 nicht gebaut")


def finite_doc(aperture_type="NA", value=0.02):
    rows = [SurfaceRow("s0", thickness=Cell(200.0)),
            SurfaceRow("s1", radius=Cell(100.0), thickness=Cell(5.0),
                       glass=Cell("N-BK7"), is_stop=True),
            SurfaceRow("s2", radius=Cell(-100.0), thickness=Cell(200.0)),
            SurfaceRow("s3")]
    sd = SystemData(aperture_type=aperture_type, aperture_value=value,
                    field_type="HEIGHT", fields=[(0.0, 1.0), (5.0, 1.0)])
    return LensDocument("endlich", sd, rows)


# --- Einzelstrahl ----------------------------------------------------------
@pytest.mark.parametrize("use_kern", ENGINES)
def test_einzelstrahl_achromat(use_kern):
    m = build(achromat())
    chief = extras.single_ray(m, 0, 0, 0, 0, use_kern=use_kern)
    assert chief.ok
    assert len(chief.rows) == len(m.doc_rows)
    assert all(abs(r.y) < 1e-9 for r in chief.rows)     # Achse
    marg = extras.single_ray(m, 0, 0, 0, 1, use_kern=use_kern)
    # Randstrahl tritt in der Höhe des EP-Radius ein (Blende = Fläche 1)
    assert marg.rows[1].y == pytest.approx(9.0, rel=1e-9)
    assert abs(marg.image[1]) < 0.05                    # nahe Fokus


@pytest.mark.parametrize("use_kern", ENGINES)
def test_einzelstrahl_gleich_wie_numpy(use_kern):
    m = build(achromat())
    a = extras.single_ray(m, 0, 1, 0, 0.7, use_kern=use_kern)
    b = extras.single_ray(m, 0, 1, 0, 0.7, use_kern=False)
    assert a.image[1] == pytest.approx(b.image[1], abs=1e-9)


# --- Verzeichnung, Farbfehler, Koeffizienten -------------------------------
def test_bildfehler_kurven_achromat():
    m = build(achromat())
    cv = extras.field_curves(m, use_kern=False)
    assert cv.field[-1] == pytest.approx(1.5)
    assert abs(cv.distortion[-1]) < 0.1
    assert np.all(cv.lateral_color[cv.primary] == 0.0)
    fs = extras.focal_shift_curve(m)
    assert fs.marks_shift[m.primary] == pytest.approx(0.0, abs=1e-9)
    co = extras.aberration_coefficients(m)
    assert set(co.values) == {"A1", "A2", "B1", "B2", "B3", "B4", "B5"}
    assert co.values["A2"] > 0                          # Bildhöhe/Feld


def test_bertele_verzeichnung_positiv():
    cv = extras.field_curves(build(bertele()))
    assert 0.0 < cv.distortion[-1] < 2.0


def test_afokal_ohne_kurven():
    rows = [SurfaceRow("s0", thickness=Cell(math.inf)),
            SurfaceRow("s1", kind="PARAXIAL", focal_length=Cell(100.0),
                       thickness=Cell(125.0), is_stop=True),
            SurfaceRow("s2", kind="PARAXIAL", focal_length=Cell(25.0),
                       thickness=Cell(30.0)),
            SurfaceRow("s3")]
    doc = LensDocument("Kepler", SystemData(aperture_value=20.0,
                                            afocal=True), rows)
    r = compute(doc)
    assert r.curves is None and r.focal is None


def test_glaskarte():
    pts = extras.glass_map(["SCHOTT"])
    bk7 = next(p for p in pts if p.name == "N-BK7")
    assert bk7.nd == pytest.approx(1.5168, abs=1e-4)
    assert bk7.vd == pytest.approx(64.17, abs=0.05)
    wl, n = extras.dispersion_curve(["SCHOTT"], "N-BK7")
    assert np.nanargmax(n) == 0                          # normale Dispersion


# --- Berichte -------------------------------------------------------------
def test_systemdaten_bericht_und_pruefung():
    r = compute(achromat())
    p = reports.prescription(r)
    names = [k for k, _ in p["system"]]
    assert "Brennweite f′" in names and "Baulänge Fläche 1 bis Bild" in names
    assert p["surfaces"][1]["glass"] == "N-SK4"
    assert p["surfaces"][4]["solves"].startswith("thickness: M")
    check = reports.system_check(r)
    assert [f.level for f in check] == ["Hinweis"]


def test_pruefung_findet_duenne_raender():
    doc = templates.lens_and_image()
    doc.set_value("s1", "thickness", 0.3)
    doc.set_semi_diameter("s1", 8.0)
    found = reports.system_check(compute(doc))
    texts = " ".join(f.text for f in found)
    assert "Mittendicke" in texts and "Randdicke" in texts


# --- Aperturtyp NA und Lösungen F, E --------------------------------------
@pytest.mark.parametrize("engine", ["numpy"] + (["kern"] if kern_k3()
                                                 else []))
def test_numerische_apertur(engine):
    r = compute(finite_doc(), Settings(engine=engine))
    c = r.model.characteristics
    assert r.model.ok and not r.issues
    d_obj_ep = 200.0                    # Blende auf Fläche 1 = EP
    n_air = r.model.resolved.indices[1]  # absolute Brechzahl der Luft
    assert c.d_ep == pytest.approx(
        2 * d_obj_ep * math.tan(math.asin(0.02 / n_air)), rel=1e-9)


def test_na_bei_unendlichem_objekt_ist_fehler():
    doc = templates.lens_and_image()
    doc.set_system(aperture_type="NA", aperture_value=0.1)
    assert not compute(doc).model.ok


def test_neue_loesungen_in_der_datei(tmp_path):
    doc = templates.lens_and_image()
    doc.set_solve("s2", "radius", FNumber(4.0))
    doc.set_solve("s1", "thickness", EdgeThickness(1.5, 6.0))
    path = tmp_path / "x.mdesign"
    fileio.save(doc, path)
    back = fileio.load(path)
    assert back.row("s2").radius.solve == FNumber(4.0)
    assert back.row("s1").thickness.solve == EdgeThickness(1.5, 6.0)


# --- Live-Änderung ---------------------------------------------------------
def test_live_aenderung_ist_ein_schritt():
    doc = templates.lens_and_image()
    n = len(doc._undo)
    doc.begin_live()
    rev = doc.revision
    for v in (90.0, 80.0, 70.0):
        doc.set_value_live("s1", "radius", v)
    assert doc.revision == rev + 3
    doc.end_live("Schieberegler")
    assert len(doc._undo) == n + 1
    doc.undo()
    assert doc.row("s1").radius.value == 100.0
    doc.begin_live()
    doc.set_value_live("s1", "radius", 50.0)
    doc.end_live("x", keep=False)
    assert doc.row("s1").radius.value == 100.0


# --- Quick Focus und Optimierung ------------------------------------------
@needs_kern
def test_quick_focus():
    doc = achromat()
    before = compute(doc).spot.fields[0].rms
    res = opt.quick_focus(doc)
    assert res["merit"] < res["merit_start"]
    last = doc.rows[-2]
    assert last.thickness.solve is None
    assert last.thickness.value == pytest.approx(res["thickness"])
    assert compute(doc).spot.fields[0].rms <= before
    doc.undo()
    assert doc.rows[-2].thickness.solve is not None


@needs_kern
def test_optimieren_auf_brennweite():
    doc = achromat()
    for rid in ("s1", "s2", "s3"):
        doc.toggle_variable(rid, "radius")
    st = opt.OptSettings(operands=[opt.Operand("efl", 250.0, 1.0)])
    vars_ = opt.variables(doc)
    assert [v.kind for v in vars_] == ["curvature"] * 3
    res = opt.run(doc, st)
    assert res.merit < res.merit_start
    assert any("Lösung" in n for n in res.notes)       # M auf Bildabstand
    opt.apply(doc, res)
    assert compute(doc).model.characteristics.f_prime == pytest.approx(
        250.0, rel=1e-3)
    doc.undo()
    assert doc.row("s1").radius.value == pytest.approx(237.9819)


@needs_kern
def test_hammer_mit_grenzen():
    doc = achromat()
    doc.toggle_variable("s1", "radius")
    doc.toggle_variable("s2", "radius")
    st = opt.OptSettings(starts=4, max_iter=30)
    res = opt.run(doc, st)
    assert res.merit <= res.merit_start
    assert "Globale Suche" in res.notes[-1]


def test_ohne_variablen_klartext():
    if not kern_k3():
        with pytest.raises(RuntimeError):
            opt.run(achromat(), opt.OptSettings())
        return
    with pytest.raises(ValueError, match="F8"):
        opt.run(achromat(), opt.OptSettings())
