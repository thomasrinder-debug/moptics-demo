"""Aberrationen: Querabweichungspolynom, Querabweichungskurven,
Spotdiagramme und Farbfehler.

Querabweichungspolynom bis zur 3. Ordnung (Smith, Modern Optical
Engineering; Master VL7). Pupillenkoordinaten in Polarform s, θ mit
y_P = s cos θ, x_P = s sin θ; Feld h in y-Richtung:

    y' = A1 s cos θ + A2 h
         + B1 s³ cos θ + B2 s² h (2 + cos 2θ)
         + (3 B3 + B4) s h² cos θ + B5 h³
    x' = A1 s sin θ
         + B1 s³ sin θ + B2 s² h sin 2θ + (B3 + B4) s h² sin θ

A1 Defokus, A2 Abbildungsmaßstab; B1 Öffnungsfehler (sphärische
Aberration), B2 Koma, B3 Astigmatismus, B4 Bildfeldwölbung (Petzval),
B5 Verzeichnung.

Mit ``normalized=True`` (Vorgabe) sind s und h auf 1 normiert (Rand der
Eintrittspupille, größtes Feld); dann sind alle Koeffizienten
Querabweichungen in mm in der Bildebene, z. B. B1 = Querabweichung des
Randstrahls durch den Öffnungsfehler.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field as dc_field

import numpy as np

from .paraxial import cardinal_points
from .pupils import Pupils, aperture_data, pupils, ray_through_pupil

TERMS = ("A1", "A2", "B1", "B2", "B3", "B4", "B5")
TERM_NAMES = {
    "A1": "Defokus",
    "A2": "Abbildungsmaßstab",
    "B1": "Öffnungsfehler",
    "B2": "Koma",
    "B3": "Astigmatismus",
    "B4": "Bildfeldwölbung",
    "B5": "Verzeichnung",
}


# ---------------------------------------------------------------------------
# Polynom
# ---------------------------------------------------------------------------
@dataclass
class AberrationCoefficients:
    """Koeffizienten A1, A2, B1 … B5 des Querabweichungspolynoms."""

    A1: float = 0.0
    A2: float = 0.0
    B1: float = 0.0
    B2: float = 0.0
    B3: float = 0.0
    B4: float = 0.0
    B5: float = 0.0
    normalized: bool = True
    s_max: float = 1.0      # Pupillenradius in mm (bei normalized)
    h_max: float = 1.0      # größtes Feld (mm oder Grad)
    rms_residual: float = math.nan  # Restfehler der Anpassung in mm
    wavelength: float = math.nan

    def as_dict(self) -> dict:
        return {t: getattr(self, t) for t in TERMS}

    def __str__(self) -> str:
        unit = "mm" if self.normalized else "(Einheiten von s, h)"
        lines = [f"Querabweichungspolynom, Koeffizienten in {unit}:"]
        for t in TERMS:
            lines.append(f"  {t} = {getattr(self, t):+.4e}  "
                         f"({TERM_NAMES[t]})")
        if math.isfinite(self.rms_residual):
            lines.append(f"  Restfehler der Anpassung "
                         f"{self.rms_residual * 1e3:.3f} µm (RMS)")
        return "\n".join(lines)


def aberration_polynomial(s, theta, h, coeffs, terms=None):
    """Querabweichung (x', y') aus dem Polynom.

    ``coeffs``: :class:`AberrationCoefficients` oder dict mit den Termen.
    ``terms``: nur diese Terme verwenden (z. B. ``["B2"]`` für reine Koma).
    """
    c = coeffs.as_dict() if hasattr(coeffs, "as_dict") else dict(coeffs)
    if terms is not None:
        c = {t: (c.get(t, 0.0) if t in terms else 0.0) for t in TERMS}
    g = {t: c.get(t, 0.0) for t in TERMS}
    s = np.asarray(s, dtype=float)
    th = np.asarray(theta, dtype=float)
    h = np.asarray(h, dtype=float)
    ct, st = np.cos(th), np.sin(th)
    y = (g["A1"] * s * ct + g["A2"] * h + g["B1"] * s**3 * ct
         + g["B2"] * s**2 * h * (2.0 + np.cos(2 * th))
         + (3 * g["B3"] + g["B4"]) * s * h**2 * ct + g["B5"] * h**3)
    x = (g["A1"] * s * st + g["B1"] * s**3 * st
         + g["B2"] * s**2 * h * np.sin(2 * th)
         + (g["B3"] + g["B4"]) * s * h**2 * st)
    return x, y


def _design(s, th, h):
    """Spalten der Ausgleichsrechnung für (y'-Gleichungen, x'-Gleichungen)."""
    ct, st = np.cos(th), np.sin(th)
    z = np.zeros_like(s)
    Y = np.column_stack([s * ct, h, s**3 * ct, s**2 * h * (2 + np.cos(2 * th)),
                         3 * s * h**2 * ct, s * h**2 * ct, h**3])
    X = np.column_stack([s * st, z, s**3 * st, s**2 * h * np.sin(2 * th),
                         s * h**2 * st, s * h**2 * st, z])
    return Y, X


# ---------------------------------------------------------------------------
# Strahlen durch die Pupille und Anpassung
# ---------------------------------------------------------------------------
def _polar_grid(n_s: int, n_theta: int):
    s = np.repeat(np.linspace(0.0, 1.0, n_s + 1)[1:], n_theta)
    th = np.tile(np.linspace(0.0, 2 * np.pi, n_theta, endpoint=False), n_s)
    return np.concatenate([[0.0], s]), np.concatenate([[0.0], th])


def fit_aberrations(system, fields, infinite: bool = False,
                    wavelength: float = 0.5876, stop: int | None = None,
                    n_s: int = 6, n_theta: int = 12,
                    normalized: bool = True) -> AberrationCoefficients:
    """Koeffizienten durch Ausgleichsrechnung an der exakten Durchrechnung.

    Strahlen von den Feldpunkten ``fields`` (Objekthöhe in mm auf Fläche 0
    bzw. Feldwinkel in Grad bei ``infinite``) durch ein Polargitter der
    Eintrittspupille; ausgewertet in der letzten Fläche (Bildebene).
    Die Koeffizienten gelten für kleine Öffnung und kleines Feld; der
    Restfehler zeigt, wie viel höhere Ordnungen ausmachen.
    """
    pp = pupils(system, infinite, stop, wavelength)
    fields = np.atleast_1d(np.asarray(fields, dtype=float))
    s_rel, th = _polar_grid(n_s, n_theta)
    px, py = s_rel * np.sin(th), s_rel * np.cos(th)
    h_max = float(np.max(np.abs(fields))) or 1.0
    s_max = pp.d_ep / 2.0
    rows_y, rows_x, vy, vx = [], [], [], []
    for f in fields:
        b = ray_through_pupil(pp, float(f), px, py, wavelength)
        out = system.trace(b)
        m = out.alive
        if infinite:
            hv = math.tan(math.radians(f)) / (math.tan(math.radians(h_max))
                                              if normalized else 1.0)
        else:
            hv = f / h_max if normalized else f
        sv = s_rel if normalized else s_rel * s_max
        Y, X = _design(sv[m], th[m], np.full(np.count_nonzero(m), hv))
        rows_y.append(Y)
        rows_x.append(X)
        vy.append(out.p[m, 1])
        vx.append(out.p[m, 0])
    M = np.vstack(rows_y + rows_x)
    v = np.concatenate(vy + vx)
    coef, *_ = np.linalg.lstsq(M, v, rcond=None)
    res = v - M @ coef
    return AberrationCoefficients(*coef, normalized=normalized,
                                  s_max=s_max, h_max=h_max,
                                  rms_residual=float(np.sqrt(np.mean(res**2))),
                                  wavelength=wavelength)


# ---------------------------------------------------------------------------
# Querabweichungskurven
# ---------------------------------------------------------------------------
@dataclass
class RayFan:
    """Querabweichung über der relativen Pupillenkoordinate.

    ``ey[i_field, i_wl, :]`` über ``p`` (meridional, Strahlen in y),
    ``ex[i_field, i_wl, :]`` über ``p`` (sagittal, Strahlen in x); bezogen
    auf den Hauptstrahl der Referenzwellenlänge (erste Wellenlänge).
    """

    p: np.ndarray
    fields: np.ndarray
    wavelengths: np.ndarray
    ey: np.ndarray
    ex: np.ndarray
    infinite: bool


def ray_fans(system, fields, wavelengths=0.5876, infinite: bool = False,
             n: int = 41, stop: int | None = None) -> RayFan:
    """Meridionale und sagittale Querabweichungskurven je Feld und λ."""
    wls = np.atleast_1d(np.asarray(wavelengths, dtype=float))
    fields = np.atleast_1d(np.asarray(fields, dtype=float))
    pp = pupils(system, infinite, stop, float(wls[0]))
    p = np.linspace(-1.0, 1.0, n)
    z = np.zeros(n)
    ey = np.full((len(fields), len(wls), n), np.nan)
    ex = np.full_like(ey, np.nan)
    for a, f in enumerate(fields):
        ref = system.trace(ray_through_pupil(pp, float(f), [0.0], [0.0],
                                             float(wls[0])))
        y0, x0 = ref.p[0, 1], ref.p[0, 0]
        for b, wl in enumerate(wls):
            om = system.trace(ray_through_pupil(pp, float(f), z, p, wl))
            os_ = system.trace(ray_through_pupil(pp, float(f), p, z, wl))
            ey[a, b] = np.where(om.alive, om.p[:, 1] - y0, np.nan)
            ex[a, b] = np.where(os_.alive, os_.p[:, 0] - x0, np.nan)
    return RayFan(p, fields, wls, ey, ex, infinite)


# ---------------------------------------------------------------------------
# Spotdiagramm
# ---------------------------------------------------------------------------
@dataclass
class SpotDiagram:
    """Getracete Bündel je Feld (alle Wellenlängen in einem Bündel)."""

    fields: np.ndarray
    wavelengths: np.ndarray
    bundles: list = dc_field(default_factory=list)
    chief: np.ndarray = None        # (n_fields, 2): x, y des Hauptstrahls
    airy_radius: float = math.nan   # mm, für die erste Wellenlänge
    infinite: bool = False

    def rms(self, i_field: int, about: str = "centroid") -> float:
        """RMS-Radius in mm um den Schwerpunkt oder den Hauptstrahl."""
        b = self.bundles[i_field]
        q = b.p[b.alive, :2]
        c = q.mean(axis=0) if about == "centroid" else self.chief[i_field]
        return float(np.sqrt(np.mean(np.sum((q - c) ** 2, axis=1))))

    def geo(self, i_field: int) -> float:
        """Größter Abstand vom Schwerpunkt in mm."""
        b = self.bundles[i_field]
        q = b.p[b.alive, :2]
        return float(np.max(np.hypot(*(q - q.mean(axis=0)).T)))

    def __str__(self) -> str:
        unit = "°" if self.infinite else " mm"
        lines = [f"Spotdiagramm, λ = "
                 f"{', '.join(f'{w:.4f}' for w in self.wavelengths)} µm, "
                 f"Airy-Radius {self.airy_radius * 1e3:.2f} µm"]
        for i, f in enumerate(self.fields):
            lines.append(f"  Feld {f:g}{unit}: RMS {self.rms(i) * 1e3:.2f} µm,"
                         f" max {self.geo(i) * 1e3:.2f} µm, "
                         f"{self.bundles[i].alive_count} Strahlen")
        return "\n".join(lines)


def spot_diagram(system, fields, wavelengths=0.5876, infinite: bool = False,
                 n_rings: int = 8, stop: int | None = None) -> SpotDiagram:
    """Spotdiagramme in der Bildebene (letzte Fläche) je Feldpunkt.

    Hexapolares Pupillenraster mit ``n_rings`` Ringen; Feld wie bei
    :func:`fit_aberrations`. Der Airy-Radius 1,22 λ N_w (wirksame
    Blendenzahl) zeigt die Beugungsgrenze.
    """
    from .rays import pupil_points

    wls = np.atleast_1d(np.asarray(wavelengths, dtype=float))
    fields = np.atleast_1d(np.asarray(fields, dtype=float))
    pp = pupils(system, infinite, stop, float(wls[0]))
    px, py = pupil_points(2.0, n_rings, "hexapolar")
    sd = SpotDiagram(fields, wls, infinite=infinite,
                     chief=np.zeros((len(fields), 2)))
    for i, f in enumerate(fields):
        b = ray_through_pupil(pp, float(f), px, py, wls, field_index=i)
        sd.bundles.append(system.trace(b))
        c = system.trace(ray_through_pupil(pp, float(f), [0.0], [0.0],
                                           float(wls[0])))
        sd.chief[i] = c.p[0, :2]
    sd.airy_radius = aperture_data(system, pp, infinite, float(wls[0])
                                   ).airy_radius
    return sd


# ---------------------------------------------------------------------------
# Farbfehler
# ---------------------------------------------------------------------------
def focal_shift(system, wavelengths, reference: float | None = None,
                start=None, stop=None) -> np.ndarray:
    """Farblängsfehler: Verschiebung des paraxialen Brennpunkts F' (mm)
    gegenüber der Referenzwellenlänge (Vorgabe: erste Wellenlänge)."""
    wls = np.atleast_1d(np.asarray(wavelengths, dtype=float))
    ref = float(wls[0]) if reference is None else reference
    b0 = cardinal_points(system, ref, start, stop).bfl
    return np.array([cardinal_points(system, w, start, stop).bfl - b0
                     for w in wls])


def lateral_color(system, field: float, wavelengths, infinite: bool = False,
                  reference: float | None = None,
                  stop: int | None = None) -> np.ndarray:
    """Farbquerfehler: Höhe des Hauptstrahls in der Bildebene je λ minus
    die Höhe bei der Referenzwellenlänge (mm). Die Pupille wird für die
    Referenzwellenlänge bestimmt."""
    wls = np.atleast_1d(np.asarray(wavelengths, dtype=float))
    ref = float(wls[0]) if reference is None else reference
    pp = pupils(system, infinite, stop, ref)
    allw = np.concatenate([[ref], wls])
    # Hauptstrahl einmal je Wellenlänge, alle in einem Bündel
    o = system.trace(ray_through_pupil(pp, field, [0.0], [0.0], allw))
    y = np.where(o.alive, o.p[:, 1], np.nan)
    return y[1:] - y[0]


def achromat_powers(f: float, v1: float, v2: float) -> tuple[float, float]:
    """Brennweiten f1, f2 eines verkitteten dünnen Achromaten.

    Bedingungen: φ1 + φ2 = φ und φ1/ν1 + φ2/ν2 = 0, also
    φ1 = φ ν1/(ν1 − ν2), φ2 = −φ ν2/(ν1 − ν2).
    """
    phi = 1.0 / f
    p1 = phi * v1 / (v1 - v2)
    p2 = -phi * v2 / (v1 - v2)
    return 1.0 / p1, 1.0 / p2


def lens_radii(f: float, n: float, shape: float = 0.0) -> tuple[float, float]:
    """Radien r1, r2 einer dünnen Linse aus Brennweite und Durchbiegung.

    1/f = (n − 1)(1/r1 − 1/r2), Formfaktor q = (r2 + r1)/(r2 − r1):
    q = 0 bikonvex symmetrisch, q = ±1 plankonvex. Radien nach der
    Zemax-Konvention (r > 0: Mittelpunkt in Lichtrichtung).
    """
    c = 1.0 / (f * (n - 1.0))          # c1 − c2
    c1 = c * (1.0 + shape) / 2.0
    c2 = c1 - c
    r1 = math.inf if c1 == 0 else 1.0 / c1
    r2 = math.inf if c2 == 0 else 1.0 / c2
    return r1, r2
