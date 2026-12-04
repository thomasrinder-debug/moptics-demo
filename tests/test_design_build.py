"""Bau des Rechenmodells: Achromat gegen paraxial.py, din.py, pupils.py."""

import math

import numpy as np
import pytest

from conftest import build_achromat
from moptics import kern
from moptics.compiled import trace_compiled
from moptics.design import (
    Cell, LensDocument, MarginalHeight, SurfaceRow, SystemData, build,
    templates,
)
from moptics.din import cardinal_points_din, system_matrix_din
from moptics.paraxial import cardinal_points
from moptics.pupils import pupils

WL = 0.5876
ENGINES = ["numpy"] + (["kern"] if kern.available() else [])


def achromat_doc(image_distance=227.5897, solve=False):
    """Achromat aus conftest.build_achromat als Dokument (Blende S1)."""
    t = Cell(image_distance, MarginalHeight(0.0) if solve else None)
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="S1", radius=Cell(237.9819),
                   thickness=Cell(25.0), glass=Cell("N-SK4"),
                   semi_diameter=10.0, is_stop=True),
        SurfaceRow("s2", comment="S2", radius=Cell(-52.9381),
                   thickness=Cell(1.82), semi_diameter=10.0),
        SurfaceRow("s3", comment="S3", radius=Cell(-50.3221),
                   thickness=Cell(2.5), glass=Cell("LF5"),
                   semi_diameter=10.0),
        SurfaceRow("s4", comment="S4", radius=Cell(-448.8330), thickness=t,
                   semi_diameter=10.0),
        SurfaceRow("s5", comment="Bild"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=18.0,
                    fields=[(0.0, 1.0), (1.5, 1.0)],
                    wavelengths=[(WL, 1.0), (0.4861, 1.0), (0.6563, 1.0)],
                    object_reference=30.0)
    return LensDocument("Achromat", sd, rows)


def test_system_gleich_wie_von_hand(schott):
    m = build(achromat_doc())
    ref = build_achromat(schott)
    assert m.ok and len(m.system) == len(ref)
    cs, cr = m.compiled, ref.compile(list(m.wavelengths))
    np.testing.assert_array_equal(cs.radius, cr.radius)
    np.testing.assert_array_equal(cs.thickness, cr.thickness)
    np.testing.assert_array_equal(cs.n, cr.n)
    # Der Halbdurchmesser beschneidet nicht (wie Zemax): ohne
    # Flächenapertur keine Apertur; mit Kreis-Flächenapertur aus dem
    # Halbdurchmesser dieselbe wie von Hand
    assert not np.any(cs.ap_a)
    from moptics.design.aperture import circle
    doc = achromat_doc()
    for r in doc.rows:
        if r.semi_diameter is not None:
            r.aperture = circle(r.semi_diameter)
    m = build(doc)
    cs = m.compiled
    np.testing.assert_array_equal(cs.ap_a, cr.ap_a)
    # gleiche Strahlen, gleiche Ergebnisse
    p = np.array([[0.0, y, 0.0] for y in np.linspace(-8, 8, 9)])
    d = np.tile([0.0, 0.0, 1.0], (9, 1))
    a = trace_compiled(cs, p, d)[0]
    b = trace_compiled(cr, p, d)[0]
    np.testing.assert_array_equal(a, b)


@pytest.mark.parametrize("engine", ENGINES)
def test_kenngroessen_achromat(schott, engine):
    m = build(achromat_doc(), engine=engine)
    c = m.characteristics
    assert c.engine == engine
    ref = build_achromat(schott)
    cp = cardinal_points(ref, WL)
    for name in ("efl", "bfl", "ffl", "h", "h_prime"):
        assert math.isclose(getattr(c, name), getattr(cp, name),
                            rel_tol=1e-11), name
    assert math.isclose(c.f_front, cp.ffl_eff, rel_tol=1e-11)
    np.testing.assert_allclose(c.matrix, cp.matrix, rtol=1e-12, atol=1e-15)
    assert not c.afocal
    # DIN 1335
    din = cardinal_points_din(ref, WL)
    np.testing.assert_allclose(c.matrix_din, system_matrix_din(ref, WL),
                               rtol=1e-12, atol=1e-15)
    assert math.isclose(c.f_prime, din.f_prime, rel_tol=1e-11)
    for name in ("f", "s_EF", "s_EH", "s_AF", "s_AH"):
        assert math.isclose(getattr(c, name), getattr(din, name),
                            rel_tol=1e-11), name
    # Pupillen: Blende S1 vorn, EPD 18 mm
    pp = pupils(ref, infinite=True, stop=1, wavelength=WL)
    assert math.isclose(c.z_ep, pp.z_ep, rel_tol=1e-11, abs_tol=1e-11)
    assert math.isclose(c.z_xp, pp.z_xp, rel_tol=1e-11)
    assert math.isclose(c.d_ep, 18.0, rel_tol=1e-12)
    assert math.isclose(c.d_xp, pp.d_xp * 18.0 / pp.d_ep, rel_tol=1e-11)
    assert math.isclose(c.f_number, abs(cp.efl) / 18.0, rel_tol=1e-11)


def test_kern_und_numpy_gleich():
    if not kern.available():
        pytest.skip("moptics._kern nicht gebaut")
    a = build(achromat_doc(), engine="kern").characteristics
    b = build(achromat_doc(), engine="numpy").characteristics
    for name in ("efl", "bfl", "ffl", "z_ep", "d_ep", "z_xp", "d_xp",
                 "f_number", "stop_radius"):
        assert math.isclose(getattr(a, name), getattr(b, name),
                            rel_tol=1e-11), name


def test_m_loesung_achromat_gleich_schnittweite(schott):
    m = build(achromat_doc(100.0, solve=True))
    t = m.resolved.values["s4"]["thickness"]
    assert math.isclose(t, cardinal_points(build_achromat(schott), WL).bfl,
                        rel_tol=1e-12)
    assert math.isclose(m.system[4].thickness, t)


def test_hauptwellenlaenge_wird_beachtet(schott):
    d = achromat_doc(solve=True)
    d.set_system(primary=2)
    m = build(d)
    cp = cardinal_points(build_achromat(schott), 0.6563)
    assert math.isclose(m.characteristics.efl, cp.efl, rel_tol=1e-11)
    assert math.isclose(m.resolved.values["s4"]["thickness"], cp.bfl,
                        rel_tol=1e-11)


@pytest.mark.parametrize("engine", ENGINES)
def test_afokales_fernrohr(engine):
    rows = [
        SurfaceRow("s0", thickness=Cell(math.inf)),
        SurfaceRow("s1", kind="PARAXIAL", comment="Objektiv",
                   focal_length=Cell(100.0), thickness=Cell(125.0),
                   is_stop=True),
        SurfaceRow("s2", kind="PARAXIAL", comment="Okular",
                   focal_length=Cell(25.0), thickness=Cell(30.0)),
        SurfaceRow("s3", comment="Auge"),
    ]
    doc = LensDocument("Kepler", SystemData(aperture_value=20.0), rows)
    m = build(doc, engine=engine)
    c = m.characteristics
    assert c.afocal
    assert math.isinf(c.efl) and math.isinf(c.bfl)
    assert any("afokal" in w.text for w in m.warnings)
    if engine == "kern":
        assert math.isclose(abs(c.angular_magnification), 4.0, rel_tol=1e-12)
    doc.set_system(afocal=True)
    assert not any("afokal" in w.text for w in build(doc, engine).warnings)


def test_fehler_liefert_kein_system():
    d = templates.lens_and_image()
    d.set_value("s1", "glass", "XYZ")
    m = build(d)
    assert not m.ok and m.system is None and m.characteristics is None


def test_modell_ist_momentaufnahme():
    d = templates.lens_and_image()
    m = build(d)
    rev = m.revision
    d.set_value("s1", "radius", 50.0)
    assert m.revision == rev
    assert m.system[1].surface.radius == 100.0
    assert build(d).revision == rev + 1
