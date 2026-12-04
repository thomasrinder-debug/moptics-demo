"""Tests des Strahldurchgangs durch Systeme."""

import math
import os

import numpy as np
import pytest

from conftest import build_achromat
from moptics import (
    AIR, VACUUM, CircularAperture, Conic, ConicMirror, OpticalSystem, Plane, RayBundle,
    Spherical, ThinLens, collimated, concat, meridional_fan, point_source,
    trace_compiled,
)

MAT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "Alt", "MOptics", "dev", "achromat.mat")


def test_thin_lens_system_focus():
    s = OpticalSystem("Linse", ambient=VACUUM)
    s.add(Plane(name="Objekt"), 10.0, VACUUM)
    s.add(ThinLens(50.0, CircularAperture(20)), 50.0)
    s.add(Plane(name="Bild"))
    out = s.trace(collimated(16, n=5))
    assert out.alive.all()
    assert out.rms_radius() < 1e-9
    s.set_thickness(1, -50.0)   # f < 0: divergiert, virtueller Fokus
    s2 = OpticalSystem("Zerstreuung", ambient=VACUUM)
    s2.add(ThinLens(-50.0, CircularAperture(20)), 20.0)
    s2.add(Plane(name="Bild"))
    out2 = s2.trace(collimated(16, n=5, z0=-5))
    assert out2.alive.all()
    assert out2.max_radius() > 8.0


def test_stopped_rays_frozen_and_indices(achromat):
    b = concat([collimated(30, n=4, z0=0), point_source((0, 0, 0), 10, 30, n=3)])
    out = achromat.trace(b)
    assert len(out) == len(b)
    vign = ~out.alive
    assert vign.any()
    assert np.all(out.stopped_at[vign] == 1)      # Fläche S1 (Index 1)
    assert np.all(out.stopped_at[out.alive] == -1)
    # gestoppte Strahlen: Ort = Treffer auf S1 in deren Koordinaten
    rho = np.hypot(out.p[vign, 0], out.p[vign, 1])
    assert np.all(rho > 10.0)
    assert np.all(out.p[out.alive, 2] == 0.0)     # lebende auf der Bildebene
    assert np.all(out.opl[out.alive] > 300.0)


def test_polychromatic_single_pass_equals_monochromatic(achromat):
    wls = [0.45, 0.5, 0.6, 0.65]
    b_all = point_source((0, 1, 0), 18, 30, n=4, wavelengths=wls)
    out_all = achromat.trace(b_all)
    for wl in wls:
        b = point_source((0, 1, 0), 18, 30, n=4, wavelengths=wl)
        out = achromat.trace(b)
        m = b_all.wavelength == wl
        assert np.allclose(out_all.p[m], out.p)
        assert np.allclose(out_all.d[m], out.d)
        assert np.allclose(out_all.opl[m], out.opl)
        assert np.array_equal(out_all.alive[m], out.alive)
    # Spotkennzahlen je Wellenlänge
    r = out_all.rms_radius(per_wavelength=True)
    assert r.shape == (4,)


def test_history_global_coordinates(achromat):
    b = collimated(10, n=2)
    out, hist = achromat.trace(b, keep_history=True)
    assert hist.shape == (6, len(b), 3)
    z = achromat.surface_z()
    assert np.allclose(z, [0, 30, 55, 56.82, 59.32, 286.9097])
    # Achsenstrahl trifft die Scheitel
    assert np.allclose(hist[:, 0, 2], z)
    assert np.allclose(hist[:, 0, :2], 0.0)


def test_reference_matches_compiled(achromat):
    """Lesbare Referenz (Surface.trace) gegen den Hot-Loop."""
    b = point_source((0, 2, 0), 18, 30, n=5, wavelengths=[0.48, 0.59])
    out = achromat.trace(b)
    cs = achromat.compile(b.wavelengths)
    p, d = b.p.copy(), b.d.copy()
    alive = np.ones(len(b), dtype=bool)
    for i, e in enumerate(achromat.entries):
        if i > 0:
            p = p - np.array([0, 0, achromat.entries[i - 1].thickness])
        n1 = cs.n[i, b.wl_index]
        n2 = cs.n[i + 1, b.wl_index]
        p, d, path, ok = e.surface.trace(p, d, n1, n2)
        alive &= ok
    assert np.allclose(p[alive], out.p[alive])
    assert np.allclose(d[alive], out.d[alive])
    assert np.array_equal(alive, out.alive)


def test_conic_mirror_system_focus():
    """Paraboloid K = −1 fokussiert Parallelstrahlen exakt in r/2 (mit Faltung)."""
    r = -400.0
    s = OpticalSystem("Parabolspiegel", ambient=VACUUM)
    s.add(Plane(name="Eintritt"), 50.0, VACUUM)
    s.add(ConicMirror(r, -1.0, CircularAperture(120)), -r / 2, fold=True)
    s.add(Plane(name="Fokus"))
    out = s.trace(collimated(100, n=6))
    assert out.alive.all()
    assert out.max_radius() < 1e-9
    # Brennpunkt liegt bei z = r/2 = −200 im Spiegelsystem, Faltung dreht z um
    z = s.surface_z()
    assert z[2] == pytest.approx(50.0 + r / 2)


def test_tilt_and_decenter_consistency():
    """Dezentrierte Linse: Achsenstrahl trifft sie um −dy versetzt."""
    s = OpticalSystem("Dezentriert", ambient=VACUUM)
    s.add(Plane(name="Objekt"), 20.0, VACUUM)
    s.add(ThinLens(50.0, CircularAperture(30)), 10.0, decenter=(0.0, 4.0))
    s.add(Plane(name="Bild"))
    out, hist = s.trace(RayBundle([[0, 0, 0]], [[0, 0, 1]]), keep_history=True)
    assert np.allclose(hist[1, 0], [0, 0, 20])          # global
    assert out.alive[0]
    # Strahl durch die Linse 4 mm unter der Mitte wird nach oben gebrochen
    assert out.d[0, 1] == pytest.approx(4.0 / math.hypot(4.0, 50.0), rel=1e-9)
    # Verkippung: Bildebene um 10° gekippt, Achsenstrahl trifft im Ursprung
    s2 = OpticalSystem("Verkippt", ambient=VACUUM)
    s2.add(Plane(name="Objekt"), 20.0, VACUUM)
    s2.add(Plane(name="Bild"), 0.0, tilt=(10.0, 0.0, 0.0))
    out2 = s2.trace(RayBundle([[0, 0, 0], [0, 1, 0]], [[0, 0, 1]]))
    assert np.allclose(out2.p[0], 0.0)
    assert abs(out2.d[0, 1]) == pytest.approx(math.sin(math.radians(10)))


def test_trace_compiled_arrays(achromat):
    b = collimated(10, n=3, wavelengths=[0.5, 0.6])
    cs = achromat.compile(b.wavelengths)
    assert cs.n.shape == (7, 2) and cs.is_rotational
    p, d, opl, alive, stopped, hist = trace_compiled(cs, b.p, b.d, b.wl_index)
    assert p.shape == b.p.shape and alive.all() and hist is None
    cs.thickness[4] = 200.0
    p2 = trace_compiled(cs, b.p, b.d, b.wl_index)[0]
    assert not np.allclose(p, p2)


@pytest.mark.skipif(not os.path.exists(MAT), reason="achromat.mat fehlt")
def test_achromat_reference_mat(schott):
    """dev/achromat.mat: Bildhöhe hd(l) eines Strahls (0, 3, 0).

    Die Datei ist nicht mit den Daten in testAchromatOB.m reproduzierbar
    (Abweichung bis 3,5 µm, vermutlich andere Flächendaten); verglichen wird
    deshalb nur der Verlauf: gleiche Lage des Minimums, Abweichung < 6 µm.
    """
    import scipy.io as sio

    m = sio.loadmat(MAT)
    wl = m["l"].ravel()
    hd = m["hd"].ravel()
    s = build_achromat(schott)
    b = RayBundle(np.tile([[0, 3, 0]], (len(wl), 1)), [[0, 0, 1]], wl)
    y = s.trace(b).p[:, 1]
    assert np.abs(y - hd).max() < 6e-3
    assert abs(wl[np.argmin(y)] - wl[np.argmin(hd)]) <= 0.02
    assert np.corrcoef(y, hd)[0, 1] > 0.99


def test_meridional_fan_and_select():
    b = meridional_fan((-5, 5), angle=-5.0, n=5, wavelengths=[0.5, 0.6])
    assert len(b) == 10 and np.allclose(b.d[:, 1], math.sin(math.radians(-5)))
    sub = b.select(b.wavelength == 0.6)
    assert len(sub) == 5 and sub.wavelengths.tolist() == [0.6]
