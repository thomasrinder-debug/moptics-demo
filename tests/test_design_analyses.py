"""Analysen für die Oberfläche (moptics.design.analyses), ohne Qt."""

import math

import numpy as np
import pytest

from moptics.design import analyses, templates
from moptics.design.analyses import Settings, compute, kern_k3
from moptics.design.examples import EXAMPLES, achromat, bertele

ENGINES = ["numpy"] + (["kern"] if kern_k3() else [])


@pytest.mark.parametrize("engine", ENGINES)
def test_achromat_vollstaendig(engine):
    doc = achromat()
    r = compute(doc, Settings(engine=engine))
    assert r.engine == engine
    assert r.model.ok
    assert r.revision == doc.revision
    assert not [i for i in r.issues if i.level == "Fehler"]
    # Layout: eine Form je Fläche, Strahlen je Feld
    assert len(r.layout.surfaces) == len(doc.rows)
    assert len(r.layout.rays) == len(doc.system.fields)
    for rp in r.layout.rays:
        assert rp.z.shape == rp.y.shape
        assert rp.ok.all()
    s1 = r.layout.surfaces[1]
    assert s1.is_stop and s1.sd >= 9.0 - 1e-9
    assert r.layout.surfaces[1].glass_after
    assert not r.layout.surfaces[2].glass_after
    # Spot: Felder × Wellenlängen
    assert len(r.spot.fields) == 3
    assert len(r.spot.wavelengths) == 3
    assert r.spot.unit == "mm"
    f0 = r.spot.fields[0]
    assert f0.n_ok == f0.n_total > 0
    assert 0 < f0.rms < 0.05
    assert f0.geo >= f0.rms
    assert r.spot.airy_radius > 0
    # Ray Fan: tangential auf der Achse punktsymmetrisch
    fan = r.fan.fields[0]
    k = len(fan.pupil) // 2
    ey = fan.ey[1]
    assert ey[k] == pytest.approx(0.0, abs=1e-9)
    np.testing.assert_allclose(ey, -ey[::-1], atol=1e-9)


@pytest.mark.skipif("kern" not in ENGINES, reason="Kern K3 nicht gebaut")
def test_kern_und_numpy_spot_gleich():
    doc = achromat()
    a = compute(doc, Settings(engine="numpy"))
    b = compute(doc, Settings(engine="kern"))
    for fa, fb in zip(a.spot.fields, b.spot.fields):
        assert fa.rms == pytest.approx(fb.rms, rel=1e-6, abs=1e-9)


def test_bertele_rechnet():
    r = compute(bertele())
    assert r.model.ok
    c = r.model.characteristics
    assert c.f_prime == pytest.approx(100.0, rel=2e-3)
    assert len(r.spot.fields) == 5
    if r.engine == "numpy":
        assert any("Strahlzielung" in i.text for i in r.issues)


def test_vorlage_linse_und_bild():
    r = compute(templates.lens_and_image(), Settings(engine="numpy"))
    assert r.model.ok
    assert r.spot.fields[0].rms > 0
    # automatische Halbdurchmesser umfassen alle Strahlen (EPD 10 mm)
    s1 = r.layout.surfaces[1]
    assert s1.sd_auto and s1.sd >= 5.0 - 1e-6


def test_afokal_in_mrad():
    # Kepler-Fernrohr aus dünnen Linsen
    from moptics.design.document import Cell, LensDocument, SurfaceRow, \
        SystemData
    rows = [
        SurfaceRow("s0", thickness=Cell(math.inf)),
        SurfaceRow("s1", kind="PARAXIAL", focal_length=Cell(100.0),
                   thickness=Cell(125.0), is_stop=True),
        SurfaceRow("s2", kind="PARAXIAL", focal_length=Cell(25.0),
                   thickness=Cell(30.0)),
        SurfaceRow("s3"),
    ]
    doc = LensDocument("Kepler", SystemData(aperture_value=20.0,
                                            afocal=True), rows)
    r = compute(doc, Settings(engine="numpy"))
    assert r.model.characteristics.afocal
    assert r.spot.unit == "mrad"
    assert math.isnan(r.spot.airy_radius)
    assert r.layout.surfaces[1].paraxial


def test_fehlerhaftes_dokument_ohne_analysen():
    doc = templates.lens_and_image()
    doc.set_value("s1", "glass", "GIBTESNICHT")
    r = compute(doc)
    assert not r.model.ok
    assert r.layout is None and r.spot is None
    assert any(i.level == "Fehler" for i in r.issues)


def test_beispiele_vollstaendig():
    assert set(EXAMPLES) == {"Achromat", "Bertele-Objektiv",
                             "Weitwinkelobjektiv", "Newton-Teleskop", "Faltspiegel 90°",
                             "Off-axis-Parabolspiegel",
                             "Transmissionsgitter (O7)", "Littrow-Gitter",
                             "ABCD-Fläche (dünne Linse)"}
    for make in EXAMPLES.values():
        doc = make()
        doc.check()
        assert analyses.compute(doc).model.ok
