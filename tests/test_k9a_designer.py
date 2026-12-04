"""Beugungsgitter und ABCD-Fläche im Designer (Kern K9a): Dokument, Datei,
Rechnung, Hinweise, Parameterkurve, Optimierung, Editor und Dialog."""

import math
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(
        os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from moptics.design import abcd, universal as uv  # noqa: E402
from moptics.design.analyses import Settings, compute, kern_k7  # noqa: E402
from moptics.design.build import build  # noqa: E402
from moptics.design.document import (  # noqa: E402
    ABCD_COLUMNS, Cell, GRATING_COLUMNS,
)
from moptics.design.examples_k9a import (  # noqa: E402
    O7_PERIOD, abcd_thin_lens, littrow_angle, littrow_grating,
    transmission_grating,
)
from moptics.design.fileio import from_dict, to_dict  # noqa: E402
from moptics.design.operands import RayOperand, RayTracer  # noqa: E402

pytestmark = [
    pytest.mark.skipif(not kern_k7(), reason="braucht den Kern (K9a)"),
    pytest.mark.filterwarnings("ignore:constrained_layout not applied"),
]

THETA_O7 = math.degrees(math.asin(0.6328 / O7_PERIOD))


# --- Dokument und Datei --------------------------------------------------------
def test_dokument_und_datei():
    doc = transmission_grating()
    doc.check()
    g = doc.row("s2")
    assert g.kind == "GRATING" and not g.is_mirror
    assert littrow_grating().row("s3").is_mirror     # Gitter mit MIRROR
    d = to_dict(doc)
    rows = {r["id"]: r for r in d["rows"]}
    assert "lines_per_um" in rows["s2"] and "grating_order" in rows["s2"]
    assert not any(c in rows["s1"] for c in (*GRATING_COLUMNS,
                                              *ABCD_COLUMNS))
    back = from_dict(d)
    assert back.row("s2").lines_per_um.value == pytest.approx(1 / O7_PERIOD)
    a = from_dict(to_dict(abcd_thin_lens()))
    assert a.row("s2").abcd_cy.value == pytest.approx(-0.01)
    assert a.row("s2").abcd_ay.value == 1.0
    # alte Datei ohne die neuen Spalten: Standardwerte
    d = to_dict(abcd_thin_lens())
    for r in d["rows"]:
        for c in ABCD_COLUMNS:
            r.pop(c, None)
    old = from_dict(d)
    assert [old.row("s2").cell(c).value for c in ABCD_COLUMNS] == [
        1, 0, 0, 1, 1, 0, 0, 1]


def test_rueckgaengig_ein_schritt():
    doc = transmission_grating()
    assert abcd.set_surface_params(doc, "s2", {"lines_per_um": 0.6,
                                               "grating_order": 2.0})
    assert doc.row("s2").grating_order.value == 2.0
    doc.undo()
    assert doc.row("s2").grating_order.value == 1.0
    assert doc.row("s2").lines_per_um.value == pytest.approx(1 / O7_PERIOD)
    assert not abcd.set_surface_params(doc, "s2", {"grating_order": 1.0})


# --- Rechnung ------------------------------------------------------------------
def test_transmissionsgitter_o7():
    m = build(transmission_grating(), engine="kern")
    t = RayTracer(m)
    assert THETA_O7 == pytest.approx(21.0, abs=0.05)
    assert t.evaluate(RayOperand("DEFL", 2)).value == pytest.approx(
        THETA_O7, abs=1e-9)
    # Linse f′ = 100 mm: Brennebene bei f′ tan θ
    assert t.evaluate(RayOperand("REAY", -1)).value == pytest.approx(
        100.0 * math.tan(math.radians(THETA_O7)), rel=1e-9)
    r = compute(transmission_grating())
    texts = [str(i) for i in r.issues]
    assert any("Gitter" in s and "Grundfläche" in s for s in texts)
    assert any("Bildfehlerkoeffizienten" in s for s in texts)


def test_littrow():
    assert littrow_angle(1.2, 0.6328) == pytest.approx(22.31, abs=0.01)
    t = RayTracer(build(littrow_grating(), engine="kern"))
    assert t.evaluate(RayOperand("DEFL", -1)).value == pytest.approx(180.0)
    assert t.evaluate(RayOperand("REAY", -1)).value == pytest.approx(
        0.0, abs=1e-9)
    assert t.evaluate(RayOperand("REAY", -1, 0, 0, 0, 1)).value == \
        pytest.approx(2.0, abs=1e-6)


def test_abcd_wie_duenne_linse():
    doc = abcd_thin_lens()
    ref = abcd_thin_lens()
    ref.set_kind("s2", "PARAXIAL")
    ref.set_value("s2", "focal_length", 100.0)
    a, b = compute(doc), compute(ref)
    assert a.model.characteristics.efl == pytest.approx(200.0 / 3.0)
    assert a.model.characteristics.efl == pytest.approx(
        b.model.characteristics.efl)
    # Lösung M (Bildlage) in der Paraxialrechnung des Designers
    assert a.model.resolved.values["s2"]["thickness"] == pytest.approx(
        b.model.resolved.values["s2"]["thickness"])
    for fa, fb in zip(a.spot.fields, b.spot.fields):
        assert fa.n_ok == fb.n_ok
        assert fa.rms == pytest.approx(fb.rms, abs=1e-9)
    # x ≠ y: Hinweis
    doc.set_value("s2", "abcd_cx", 0.0)
    assert any("x und y" in str(i) for i in build(doc).issues)


def test_din_umrechnung():
    z = abcd.thin_lens(50.0)
    assert z == (1.0, 0.0, -0.02, 1.0)
    assert abcd.to_din(z) == (1.0, -0.0, 0.02, 1.0)
    assert abcd.thin_lens(50.0, "DIN")[2] == pytest.approx(0.02)
    m = (0.9, 12.0, -0.03, 0.7)
    assert abcd.from_din(abcd.to_din(m)) == m
    assert abcd.focal_length(abcd.to_din(z), "DIN") == pytest.approx(50.0)
    assert abcd.determinant(m) == pytest.approx(0.9 * 0.7 + 12.0 * 0.03)


def test_ordnung_nicht_ausbreitungsfaehig():
    doc = transmission_grating()
    doc.set_value("s2", "grating_order", 3.0)     # 3·0,6328/1,764 > 1
    r = compute(doc, Settings(extras=False))
    assert r.spot.fields[0].n_ok == 0
    w = [i for i in r.issues if i.column == "grating_order"]
    assert len(w) == 1 and w[0].row_id == "s2"
    assert "Beugungsordnung" in str(w[0])
    t = RayTracer(r.model)
    v = t.evaluate(RayOperand("DEFL", 2))
    assert math.isnan(v.value) and "Gitterordnung" in v.reason


def test_ohne_kern_klarer_hinweis():
    r = compute(transmission_grating(), Settings(engine="numpy",
                                                 extras=False))
    assert any("Rechenkern" in str(i) for i in r.issues)


# --- Parameterkurve ------------------------------------------------------------
def test_parameterkurve_ablenkung_ueber_wellenlaenge():
    s = uv.sweep(transmission_grating(), uv.SystemParameter("wavelength", 0),
                 0.4, 2.0, 33, RayOperand("DEFL", 2))
    ok = ~np.isnan(s.y)
    want = np.degrees(np.arcsin(s.x[ok] / O7_PERIOD))
    assert np.max(np.abs(s.y[ok] - want)) < 1e-9
    assert np.all(s.x[ok] < O7_PERIOD) and np.all(s.x[~ok] > O7_PERIOD)
    assert all("Gitterordnung" in r for r in np.array(s.reasons)[~ok])
    # Gitter T als unabhängige Größe
    s2 = uv.sweep(transmission_grating(), uv.CellParameter(
        "s2", "lines_per_um"), 0.1, 0.6, 6, RayOperand("DEFL", 2))
    assert s2.y == pytest.approx(np.degrees(np.arcsin(0.6328 * s2.x)))


# --- Optimierung ---------------------------------------------------------------
def test_optimierung_gitter_variable():
    from moptics.design import optimize as opt
    from moptics.design.document import Variable
    doc = transmission_grating()
    doc.set_solve("s2", "lines_per_um", Variable())
    vars_ = opt.variables(doc)
    assert [v.kind for v in vars_] == ["grating_t"]
    st = opt.OptSettings(operands=[opt.Operand("DEFL", 30.0, 1.0, 2)],
                         spot_weight=0.0, max_iter=50)
    res = opt.run(doc, st)
    assert res.x[0] == pytest.approx(0.5 / 0.6328, rel=1e-6)
    doc2 = abcd_thin_lens()
    doc2.set_solve("s2", "abcd_cy", Variable())
    doc2.set_solve("s1", "abcd_cy", Variable())     # Paraxial: ignoriert
    assert [(v.row_id, v.kind) for v in opt.variables(doc2)] == [
        ("s2", "value")]


# --- Oberfläche ----------------------------------------------------------------
def test_editor_par_spalten(qtbot):
    from moptics.gui.lens_table import COLUMNS, LensTableModel, inactive
    doc = abcd_thin_lens()
    m = LensTableModel(doc)
    col = {k: i for i, (_, k, _) in enumerate(COLUMNS)}
    i = doc.index_of("s2")
    idx = m.index(i, col["par7"])
    assert m.column_key(idx) == "abcd_cy"
    assert m.data(idx).replace("−", "-").replace(",", ".") == "-0.01"
    assert m.column_key(m.index(i, col["order"])) == "abcd_by"
    assert inactive(doc.rows[i], "radius", i, len(doc.rows) - 1)
    m.set_header_kind("ABCD")
    from PySide6.QtCore import Qt
    assert m.headerData(col["par7"], Qt.Horizontal) == "Cy"
    assert m.setData(m.index(i, col["par7"]), "-0.02")
    assert doc.row("s2").abcd_cy.value == -0.02
    g = transmission_grating()
    m2 = LensTableModel(g)
    j = g.index_of("s2")
    assert m2.column_key(m2.index(j, col["decenter_x"])) == "lines_per_um"
    assert m2.column_key(m2.index(j, col["decenter_y"])) == "grating_order"
    assert m2.data(m2.index(j, col["par7"])) is None
    m2.set_header_kind("GRATING")
    assert "Linien" in m2.headerData(col["decenter_x"], Qt.Horizontal)


def test_dialog_abcd_din(qtbot):
    from moptics.gui.geometry_dialogs import SurfaceDialog
    doc = abcd_thin_lens()
    dlg = SurfaceDialog(doc, "s2")
    qtbot.addWidget(dlg)
    box = dlg.special_box
    assert box is not None and dlg.tabs.tabText(0) == "ABCD"
    box.set_convention("DIN")
    assert box.spins[2].value() == pytest.approx(0.01)     # C = +1/f′
    box.spins[2].setValue(0.02)                             # f′ = 50 mm
    v = dlg.special_values()
    assert v["abcd_cx"] == pytest.approx(-0.02)
    assert v["abcd_cy"] == pytest.approx(-0.02)            # y wie x
    assert "50" in box.result.text()
    g = transmission_grating()
    dg = SurfaceDialog(g, "s2")
    qtbot.addWidget(dg)
    dg.special_box.g.setValue(2.0)
    assert dg.special_values()["lines_per_um"] == pytest.approx(0.5)


def test_layout_und_3d_kennzeichnung():
    r = compute(transmission_grating(), Settings(extras=False))
    kinds = [s.kind for s in r.layout.surfaces]
    assert "GRATING" in kinds
    from moptics.design import scene3d
    sc = scene3d.build_scene(r)
    grat = [s for s in sc.surfaces if s.kind == "GRATING"]
    assert grat and len(scene3d.grating_lines(grat[0])) > 5
    r2 = compute(abcd_thin_lens(), Settings(extras=False))
    assert "ABCD" in [s.kind for s in r2.layout.surfaces]
