"""Tests der paraxialen Rechnung."""

import numpy as np
import pytest

from moptics import (
    VACUUM, CircularAperture, ConstantIndex, OpticalSystem, Plane, RayBundle, Spherical,
    ThinLens, cardinal_points, image_distance, longitudinal_chromatic, magnification,
    paraxial_trace, system_matrix,
)


def test_lensmaker_biconvex():
    """Bikonvexlinse r = ±400, d = 50, n = 1,6 (Beispiel aus der alten Vorlesung)."""
    n, r1, r2, d = 1.6, 400.0, -400.0, 50.0
    s = OpticalSystem("Bikonvex", ambient=VACUUM)
    s.add(Spherical(r1, CircularAperture(40)), d, ConstantIndex(n))
    s.add(Spherical(r2, CircularAperture(40)), 0.0, VACUUM)
    cp = cardinal_points(s)
    phi = (n - 1) * (1 / r1 - 1 / r2 + (n - 1) * d / (n * r1 * r2))
    assert cp.efl == pytest.approx(1 / phi, rel=1e-12)
    # Hauptebenen der dicken Linse
    h = -cp.efl * (n - 1) * d / (n * r2)
    h2 = -cp.efl * (n - 1) * d / (n * r1)
    assert cp.h == pytest.approx(h, rel=1e-12)
    assert cp.h_prime == pytest.approx(h2, rel=1e-12)
    assert cp.n_front == pytest.approx(cp.h) and cp.n_back == pytest.approx(cp.h_prime)


def test_two_thin_lenses():
    f1 = f2 = 15.0
    e = 60.0
    s = OpticalSystem("Zweilinser", ambient=VACUUM)
    s.add(ThinLens(f1), e)
    s.add(ThinLens(f2), 0.0)
    cp = cardinal_points(s)
    phi = 1 / f1 + 1 / f2 - e / (f1 * f2)
    assert cp.power == pytest.approx(phi)
    assert cp.efl == pytest.approx(1 / phi)


def test_achromat_efl_vs_raytrace(achromat):
    """Paraxiale Schnittweite gegen den Fokus eines achsnahen Strahls (< 0,1 %)."""
    cp = cardinal_points(achromat)
    b = RayBundle([[0, 0.01, 0]], [[0, 0, 1]], 0.5876)
    out = achromat.trace(b)
    # out.p liegt in der Bildebene (227.5897 hinter S4); Fokus: y = 0
    t = -out.p[0, 1] / out.d[0, 1]
    z_focus = achromat.entries[4].thickness + out.p[0, 2] + t * out.d[0, 2]
    assert abs(z_focus - cp.bfl) / cp.bfl < 1e-3
    assert 240 < cp.efl < 250
    # Farblängsfehler: Minimum der Schnittweite im Grünen
    wls = np.linspace(0.4, 0.7, 31)
    bfl = longitudinal_chromatic(achromat, wls)
    assert 0.45 < wls[np.argmin(bfl)] < 0.60


def test_imaging_and_trace(achromat):
    cp = cardinal_points(achromat)
    so = 500.0
    si = image_distance(achromat, so)
    m = magnification(achromat, so)
    # Abbildungsgleichung mit Hauptebenen
    a = so + cp.h          # Objekt → H (H liegt cp.h hinter dem ersten Scheitel)
    b = si - cp.h_prime    # H' → Bild
    assert 1 / a + 1 / b == pytest.approx(1 / cp.efl, rel=1e-9)
    assert m == pytest.approx(-b / a, rel=1e-9)
    y, u = paraxial_trace(achromat, 0.0, 0.01)
    assert y.shape == (7,) and y[0] == 0.0 and y[1] == 0.0
    assert y[2] == pytest.approx(0.3)   # nach S1: 30 mm Übertrag mit u = 0,01


def test_rejects_tilted():
    s = OpticalSystem("Kipp", ambient=VACUUM)
    s.add(Plane(name="O"), 10.0)
    s.add(ThinLens(20.0), 10.0, tilt=(5.0, 0.0, 0.0))
    with pytest.raises(ValueError):
        system_matrix(s)
