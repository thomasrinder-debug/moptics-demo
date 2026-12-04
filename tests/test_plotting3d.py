"""Tests für die Plotly-3D-Ansicht (werden ohne Plotly übersprungen)."""

import numpy as np
import pytest

pytest.importorskip("plotly")

from moptics import (  # noqa: E402
    AIR, AnnularAperture, CircularAperture, ConicMirror, GlassCatalog,
    OpticalSystem, Plane, Spherical, ThinLens, collimated, point_source, stop,
)
from moptics.plotting3d import figure_3d, write_html_3d  # noqa: E402


def _achromat():
    schott = GlassCatalog("SCHOTT")
    s = OpticalSystem("Achromat")
    s.add(Plane(name="Objekt"), 30, AIR)
    s.add(Spherical(237.9819, CircularAperture(20), "S1"), 25, schott["N-SK4"])
    s.add(Spherical(-52.9381, CircularAperture(20), "S2"), 1.82, AIR)
    s.add(Spherical(-50.3221, CircularAperture(20), "S3"), 2.5, schott["LF5"])
    s.add(Spherical(-448.8330, CircularAperture(20), "S4"), 227.5897, AIR)
    s.add(Plane(CircularAperture(10), "Bild"))
    return s


def _folded_mirror():
    """Parabolspiegel mit Faltung und Lochblende (wie Hubble, verkleinert)."""
    s = OpticalSystem("Spiegel")
    s.add(stop(100.0, inner_diameter=10.0, name="Eintritt"), 300.0, AIR)
    s.add(ConicMirror(-600.0, -1.0, AnnularAperture(100.0, 10.0), "M1"),
          300.0, AIR, fold=True)
    s.add(Plane(CircularAperture(20.0), "Bild"))
    return s


def _thin_lenses():
    s = OpticalSystem("Lupe")
    s.add(Plane(name="Objekt"), 20.0, AIR)
    s.add(ThinLens(20.0, CircularAperture(10.0), "L1"), 30.0, AIR)
    s.add(stop(6.0, name="Blende"), 10.0, AIR)
    s.add(ThinLens(25.0, CircularAperture(10.0), "L2"), 25.0, AIR)
    s.add(Plane(CircularAperture(10.0), "Bild"))
    return s


@pytest.mark.parametrize("make, bundle_fn", [
    (_achromat, lambda: collimated(18, n=4, wavelengths=[0.48, 0.55, 0.65])),
    (_folded_mirror, lambda: collimated(180, n=4, wavelengths=[0.55])),
    (_thin_lenses, lambda: point_source((0, 2, 0), 10.0, 20.0, n=5)),
])
@pytest.mark.parametrize("color_by", ["field", "wavelength", None])
def test_figure_builds(make, bundle_fn, color_by):
    s = make()
    b = bundle_fn()
    out, hist = s.trace(b, keep_history=True)
    fig = figure_3d(s, hist, bundle=b, color_by=color_by, lead_in=5.0)
    kinds = {type(t).__name__ for t in fig.data}
    assert "Mesh3d" in kinds and "Scatter3d" in kinds
    # Strahlspuren liegen im Koordinatenbereich der History
    finite = np.asarray(hist)[np.isfinite(np.asarray(hist)[..., 0])]
    for tr in fig.data:
        if type(tr).__name__ == "Scatter3d":
            xs = np.array([v for v in tr.x if v is not None], dtype=float)
            assert xs.min() >= finite[:, 2].min() - 5.0 - 1e-9
            assert xs.max() <= finite[:, 2].max() + 1e-9


def test_folded_mirror_geometry():
    """Nach der Faltung liegt die Bildebene vor dem Spiegel (kleineres z)."""
    s = _folded_mirror()
    fig = figure_3d(s)
    meshes = [t for t in fig.data if type(t).__name__ == "Mesh3d"]
    z_by_name = {t.name: float(np.mean(t.x)) for t in meshes}
    m1 = next(v for k, v in z_by_name.items() if k.startswith("M1"))
    img = next(v for k, v in z_by_name.items() if "Bild" in k)
    assert img < m1


def test_write_html(tmp_path):
    s = _achromat()
    b = collimated(18, n=3)
    _, hist = s.trace(b, keep_history=True)
    path = write_html_3d(figure_3d(s, hist, bundle=b), str(tmp_path / "a.html"))
    text = open(path, encoding="utf-8").read()
    assert "plotly" in text.lower() and "Achromat" in text
