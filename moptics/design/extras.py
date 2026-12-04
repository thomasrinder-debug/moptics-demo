"""Zusatzanalysen des Designers (ohne Qt): Strahl durchrechnen, Verzeichnung,
Farbfehler, Querabweichungs-Koeffizienten, Glaskarte.

Alles rechnet auf einem :class:`~moptics.design.build.DesignModel` einer
Revision, im Arbeitsthread wie :func:`moptics.design.analyses.compute`.
Strahlen starten über :class:`~moptics.design.analyses._Launcher` (Kern mit
Strahlzielung, sonst numpy über die paraxiale Eintrittspupille).
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

import numpy as np

from ..aberrations import TERM_NAMES, TERMS, fit_aberrations
from ..materials import GlassCatalog
from ..paraxial import cardinal_points
from ..surfaces import CircularAperture
from .. import _profil
from .analyses import _image, _Launcher, kern_k3
from .build import DesignModel
from .i18n import Msg, ray_status


# ---------------------------------------------------------------------------
# Einzelner Strahl (Zemax „Single Ray Trace“)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RayRow:
    """Ein Durchstoßpunkt: Fläche, Ort global (mm), Richtung danach
    (Kosinus L, M, N), Winkel zur Achse in Grad."""

    index: int
    label: str
    x: float
    y: float
    z: float
    L: float
    M: float
    N: float
    angle: float


@dataclass(frozen=True)
class SingleRay:
    hx: float
    hy: float
    px: float
    py: float
    wavelength: float
    rows: list
    ok: bool
    status: str
    image: tuple            # (x, y) in mm bzw. Winkel in mrad (afokal)
    engine: str


def single_ray(model: DesignModel, hx: float = 0.0, hy: float = 1.0,
               px: float = 0.0, py: float = 1.0, wl: int | None = None,
               use_kern: bool | None = None) -> SingleRay:
    """Einen Strahl mit normierten Koordinaten durchrechnen.

    Hx, Hy: Feld bezogen auf das größte Feld (1 = Rand); Px, Py: Pupille
    bezogen auf ihren Rand. ``wl``: Index der Wellenlänge (Vorgabe:
    Hauptwellenlänge).
    """
    if not model.ok:
        raise ValueError(Msg("extras.no_model"))
    use_kern = kern_k3() if use_kern is None else use_kern
    use_kern = use_kern or _profil.PROFIL == "demo"   # Demo: nur Kern
    wl = model.primary if wl is None else wl
    la = _Launcher(model, use_kern)
    if use_kern:
        from .. import kern
        p, d, ok = kern.launch(la.ks, la.st, np.array([hx]), np.array([hy]),
                               np.array([px]), np.array([py]), wl)
    else:
        fx, fy = hx * la.max_field, hy * la.max_field
        target = np.array([[px * la.r_ep, py * la.r_ep, la.z_ep]])
        if model.infinite:
            d = np.array([[math.tan(math.radians(fx)),
                           math.tan(math.radians(fy)), 1.0]])
            p = target - d * la.z_ep
        else:
            p = np.array([[fx, fy, 0.0]])
            d = target - p
        d = d / np.linalg.norm(d, axis=1)[:, None]
        ok = np.array([True])
    labels = model.labels or tuple(str(i) for i in range(len(
        model.compiled.surfaces)))
    if not bool(np.asarray(ok)[0]):
        return SingleRay(hx, hy, px, py, model.wavelengths[wl], [], False,
                         Msg("extras.ray_not_launched"),
                         (math.nan, math.nan), "kern" if use_kern else "numpy")
    res = la.trace(np.asarray(p), np.asarray(d), wl, history=True)
    h = res.history[:, 0, :]
    rows = []
    n_s = h.shape[0]
    last = int(res.stopped_at[0]) if not res.alive[0] else n_s - 1
    for i in range(n_s):
        if i > last or not np.all(np.isfinite(h[i])):
            break
        if i < n_s - 1 and i < last and np.all(np.isfinite(h[i + 1])):
            v = h[i + 1] - h[i]
            nv = np.linalg.norm(v)
            v = v / nv if nv > 0 else np.asarray(res.d[0])
        else:
            v = np.asarray(res.d[0])
        ang = math.degrees(math.atan2(math.hypot(v[0], v[1]), v[2]))
        if v[1] < 0:
            ang = -ang
        rows.append(RayRow(i, labels[i] if i < len(labels) else str(i),
                           *map(float, h[i]), *map(float, v), ang))
    img = _image(res, bool(model.doc_system.afocal))[0]
    return SingleRay(hx, hy, px, py, model.wavelengths[wl], rows,
                     bool(res.alive[0]),
                     ray_status(res.status[0], res.stopped_at[0]),
                     (float(img[0]), float(img[1])), res.engine)


# ---------------------------------------------------------------------------
# Verzeichnung und Farbquerfehler über das Feld
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FieldCurves:
    """Über dem Feld (``field``: Winkel in Grad bzw. Objekthöhe in mm):
    ``distortion`` in % (Hauptwellenlänge), ``y_real``, ``y_paraxial`` in
    mm, ``lateral_color[k]`` Höhe bei Wellenlänge k minus Höhe bei der
    Hauptwellenlänge in µm."""

    field: np.ndarray
    distortion: np.ndarray
    y_real: np.ndarray
    y_paraxial: np.ndarray
    lateral_color: list
    wavelengths: tuple
    primary: int
    field_unit: str


def field_curves(model: DesignModel, n: int = 21,
                 use_kern: bool | None = None) -> FieldCurves | None:
    """Hauptstrahlen über das Feld: Verzeichnung und Farbquerfehler.
    Afokale Systeme: None (Verzeichnung als Winkel folgt später)."""
    if not model.ok or model.doc_system.afocal:
        return None
    use_kern = kern_k3() if use_kern is None else use_kern
    use_kern = use_kern or _profil.PROFIL == "demo"   # Demo: nur Kern
    fmax = max((abs(float(y)) for y, _ in model.doc_system.fields),
               default=0.0)
    if fmax == 0.0:
        return None
    f0 = fmax * 1e-4
    fields = np.concatenate([[f0], fmax * np.linspace(0.0, 1.0, n)[1:]])
    la = _Launcher(model, use_kern, fields=fields)
    n_wl = len(model.wavelengths)
    y = np.full((n_wl, len(fields)), np.nan)
    for k in range(n_wl):
        for j in range(len(fields)):
            p, d, ok = la.rays(j, [0.0], [0.0], k)
            if not bool(np.asarray(ok)[0]):
                continue
            res = la.trace(np.asarray(p), np.asarray(d), k)
            y[k, j] = _image(res, False)[0, 1]
    yp = y[model.primary]
    if model.infinite:
        scale = yp[0] / math.tan(math.radians(f0))
        y_par = scale * np.tan(np.radians(fields))
    else:
        y_par = yp[0] / f0 * fields
    with np.errstate(invalid="ignore", divide="ignore"):
        dist = 100.0 * (yp - y_par) / y_par
    lat = [1000.0 * (y[k] - yp)[1:] for k in range(n_wl)]
    return FieldCurves(fields[1:], dist[1:], yp[1:], y_par[1:], lat,
                       tuple(model.wavelengths), model.primary,
                       "°" if model.infinite else "mm")


# ---------------------------------------------------------------------------
# Farblängsfehler
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FocalShift:
    """Paraxiale Lage des Bildbrennpunkts über λ relativ zur
    Hauptwellenlänge (µm); ``marks``: die Wellenlängen des Systems."""

    wavelength: np.ndarray
    shift: np.ndarray
    marks: tuple
    marks_shift: tuple
    primary: float


def focal_shift_curve(model: DesignModel, n: int = 41) -> FocalShift | None:
    if not model.ok or model.characteristics is None or \
            model.characteristics.afocal:
        return None
    wls = np.asarray(model.wavelengths, dtype=float)
    lo, hi = float(wls.min()), float(wls.max())
    if hi - lo < 1e-6:
        lo, hi = lo - 0.1, hi + 0.1
    pad = 0.1 * (hi - lo)
    grid = np.linspace(lo - pad, hi + pad, n)
    ref = float(model.wavelengths[model.primary])

    def bfl(w):
        try:
            return cardinal_points(model.system, float(w)).bfl
        except (ValueError, ZeroDivisionError):
            return math.nan
    b0 = bfl(ref)
    shift = np.array([bfl(w) - b0 for w in grid]) * 1000.0
    marks = tuple((bfl(w) - b0) * 1000.0 for w in wls)
    return FocalShift(grid, shift, tuple(map(float, wls)), marks, ref)


# ---------------------------------------------------------------------------
# Koeffizienten des Querabweichungspolynoms
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Coefficients:
    values: dict              # Term → mm
    names: dict               # Term → Klartext
    s_max: float
    h_max: float
    rms_residual: float
    wavelength: float


def aberration_coefficients(model: DesignModel) -> Coefficients | None:
    """A1, A2, B1 … B5 nach Smith durch Ausgleich an der exakten
    Durchrechnung (numpy, ohne Strahlzielung)."""
    if not model.ok or model.doc_system.afocal:
        return None
    fields = [abs(float(y)) for y, _ in model.doc_system.fields]
    if max(fields, default=0.0) == 0.0:
        fields = [0.0]
    wl = float(model.wavelengths[model.primary])
    system = model.system
    c = model.characteristics
    if system.entries[model.stop].surface.aperture is None:
        if c is None or not math.isfinite(c.stop_radius):
            return None
        system = copy.deepcopy(system)          # Blende braucht einen Radius
        system.entries[model.stop].surface.aperture = CircularAperture(
            2.0 * float(c.stop_radius))           # Durchmesser
    ac = fit_aberrations(system, sorted(set(fields)),
                         infinite=model.infinite, wavelength=wl,
                         stop=model.stop)
    return Coefficients({t: float(getattr(ac, t)) for t in TERMS},
                        dict(TERM_NAMES), float(ac.s_max), float(ac.h_max),
                        float(ac.rms_residual), wl)


# ---------------------------------------------------------------------------
# Glaskarte
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GlassPoint:
    catalog: str
    name: str
    nd: float
    vd: float


def glass_map(catalogs) -> list[GlassPoint]:
    """nd und Abbe-Zahl νd = (nd − 1)/(nF − nC) aller Gläser der
    Kataloge."""
    out = []
    for cat in catalogs:
        try:
            gc = GlassCatalog(cat)
        except (OSError, KeyError, ValueError):
            continue
        for name in gc.names():
            try:
                g = gc[name]
                nd, nf, nc = float(g.nd), float(g.nF), float(g.nC)
            except Exception:  # noqa: BLE001 - Glas ohne sichtbaren Bereich
                continue
            if nf > nc and nd > 1.0:
                out.append(GlassPoint(gc.name, name, nd,
                                      (nd - 1.0) / (nf - nc)))
    return out


def dispersion_curve(catalogs, name: str, lo: float = 0.38,
                     hi: float = 1.0, n: int = 121):
    """(λ, n(λ)) eines Glases, nur im gültigen Bereich des Katalogs."""
    from .solve import find_glass
    g = find_glass(name, catalogs)
    wl = np.linspace(lo, hi, n)
    vals = []
    for w in wl:
        try:
            vals.append(float(g(w)))
        except Exception:  # noqa: BLE001 - außerhalb des Bereichs
            vals.append(math.nan)
    return wl, np.array(vals)


__all__ = [
    "Coefficients", "FieldCurves", "FocalShift", "GlassPoint", "RayRow",
    "SingleRay", "aberration_coefficients", "dispersion_curve",
    "field_curves", "focal_shift_curve", "glass_map", "single_ray",
]
