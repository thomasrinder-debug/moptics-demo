"""Auswertungen: Fokussuche, Spot über Wellenlänge, Farbfehler, Querabweichung,
Zielfunktionen für die Optimierung.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize_scalar

from .compiled import CompiledSystem, Workspace, rms_spot_radius, trace_compiled
from .paraxial import cardinal_points
from .rays import RayBundle, meridional_fan


# ---------------------------------------------------------------------------
# Zielfunktionen auf dem kompilierten System (für Optimierung)
# ---------------------------------------------------------------------------
class Merit:
    """Aufrufbare Zielfunktion mit wiederverwendeten Puffern und Zähler.

    ``Merit(cs, bundle)()`` liefert den RMS-Spotradius der lebenden Strahlen
    an der letzten Fläche; ``calls`` zählt die Trace-Aufrufe.
    """

    def __init__(self, cs: CompiledSystem, bundle: RayBundle):
        self.cs = cs
        self.p = bundle.p
        self.d = bundle.d
        self.wl_index = bundle.wl_index
        self.workspace = Workspace(len(bundle))
        self.calls = 0

    def trace(self):
        self.calls += 1
        return trace_compiled(self.cs, self.p, self.d, self.wl_index,
                              workspace=self.workspace)

    def __call__(self) -> float:
        p, d, opl, alive, stopped, _ = self.trace()
        return rms_spot_radius(p, alive)


def merit_rms_spot(cs: CompiledSystem, bundle: RayBundle,
                   workspace: Workspace | None = None) -> float:
    """RMS-Spotradius an der letzten Fläche (Beispiel einer Zielfunktion)."""
    p, d, opl, alive, stopped, _ = trace_compiled(
        cs, bundle.p, bundle.d, bundle.wl_index, workspace=workspace)
    return rms_spot_radius(p, alive)


# ---------------------------------------------------------------------------
# Fokussuche (Vorlage dev/QuickFocusZRms.m, hier RMS statt Maximalradius)
# ---------------------------------------------------------------------------
@dataclass
class FocusResult:
    thickness: float
    radius: float
    calls: int

    def __str__(self) -> str:
        return (f"Fokus: Dicke {self.thickness:.4f} mm, "
                f"Spotradius {self.radius:.6f} mm "
                f"({self.calls} Trace-Aufrufe)")


def quick_focus(system, bundle: RayBundle, surface_index: int | None = None,
                z_min: float | None = None, z_max: float | None = None,
                metric: str = "rms") -> FocusResult:
    """Dicke VOR der Fläche ``surface_index`` (Vorgabe: letzte Fläche) so
    wählen, dass der Spotradius dort minimal wird (bounded Brent).

    Das System wird auf den gefundenen Wert gesetzt.
    """
    if surface_index is None:
        surface_index = len(system) - 1
    i = surface_index - 1
    t0 = system.entries[i].thickness
    if z_min is None:
        z_min = 0.5 * t0
    if z_max is None:
        z_max = 1.5 * t0
    cs = system.compile(bundle.wavelengths)
    ws = Workspace(len(bundle))
    calls = 0

    def f(t):
        nonlocal calls
        calls += 1
        cs.thickness[i] = t
        p, d, opl, alive, stopped, _ = trace_compiled(
            cs, bundle.p, bundle.d, bundle.wl_index, workspace=ws)
        if metric == "max":
            q = p[alive, :2]
            if len(q) == 0:
                return math.inf
            return float(np.hypot(*(q - q.mean(axis=0)).T).max())
        return rms_spot_radius(p, alive)

    res = minimize_scalar(f, bounds=(z_min, z_max), method="bounded",
                          options={"xatol": 1e-6})
    system.set_thickness(i, float(res.x))
    return FocusResult(float(res.x), float(res.fun), calls)


# ---------------------------------------------------------------------------
# Spot und Farbfehler
# ---------------------------------------------------------------------------
def spot_matrix(bundle: RayBundle, metric: str = "rms"):
    """Spotradius je (Feld, Wellenlänge) aus EINEM getraceten Bündel.

    Rückgabe (fields, wavelengths, matrix) mit matrix[i_field, i_wl].
    """
    fields = np.unique(bundle.field)
    wls = bundle.wavelengths
    out = np.full((len(fields), len(wls)), np.nan)
    for a, fi in enumerate(fields):
        for b, wl in enumerate(wls):
            m = bundle.alive & (bundle.field == fi) & (bundle.wavelength == wl)
            if not m.any():
                continue
            q = bundle.p[m, :2]
            r = np.hypot(*(q - q.mean(axis=0)).T)
            out[a, b] = r.max() if metric == "max" else math.sqrt(np.mean(r * r))
    return fields, wls, out


def spot_vs_wavelength(system, bundle_factory, wavelengths) -> np.ndarray:
    """RMS-Spotradius je λ; ``bundle_factory(wl)`` liefert das Startbündel."""
    wls = np.atleast_1d(np.asarray(wavelengths, dtype=float))
    out = np.empty(len(wls))
    for k, wl in enumerate(wls):
        out[k] = system.trace(bundle_factory(wl)).rms_radius()
    return out


def longitudinal_chromatic(system, wavelengths, start=None, stop=None) -> np.ndarray:
    """Paraxiale Schnittweite BFL(λ) hinter dem letzten optisch wirksamen Scheitel."""
    wls = np.atleast_1d(np.asarray(wavelengths, dtype=float))
    return np.array([cardinal_points(system, wl, start, stop).bfl for wl in wls])


def transverse_ray_fan(system, field_angle: float = 0.0, wavelength: float = 0.5876,
                       n: int = 51, pupil_diameter: float | None = None,
                       z0: float = 0.0):
    """Querabweichung Δy an der letzten Fläche über der Pupillenhöhe.

    Meridionalfächer unter ``field_angle`` (Grad) durch die Pupille mit
    ``pupil_diameter`` (Vorgabe: Apertur der ersten optischen Fläche).
    Rückgabe (y_pupil, dy) mit dy = y − y_Hauptstrahl (Strahl bei y_pupil = 0).
    """
    if pupil_diameter is None:
        for e in system.entries:
            if e.surface.aperture is not None:
                pupil_diameter = 2.0 * e.surface.aperture.a
                break
        else:
            raise ValueError("pupil_diameter angeben: keine Apertur im System.")
    a = pupil_diameter / 2.0
    b = meridional_fan((-a, a), field_angle, n, wavelength, z0=z0)
    out = system.trace(b)
    yp = b.p[:, 1]
    y = np.where(out.alive, out.p[:, 1], np.nan)
    k = np.argmin(np.abs(yp))
    return yp, y - y[k]
