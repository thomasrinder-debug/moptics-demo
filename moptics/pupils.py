"""Blenden und Pupillen in paraxialer Näherung.

Voraussetzungen: zentriertes System, Fläche 0 ist die Objektebene (bei
endlichem Objekt) bzw. eine Bezugsebene (bei unendlich fernem Objekt),
die letzte Fläche ist die Bildebene. Alle Lagen ``z`` sind globale
Achsenlagen, gemessen vom Scheitel der Fläche 0, positiv in Lichtrichtung.

Rechenweg (interne (y, u)-Matrizen, vgl. Master VL6):

- Eintrittspupille: Bild der Blende durch die Flächen davor. Mit der
  Matrix [[A, B], [C, D]] von Fläche 0 bis zur Blende liegt sie bei
  z_EP = B/A, ihr Durchmesser ist D_Blende/A.
- Austrittspupille: Bild der Blende durch die Flächen dahinter. Mit der
  Matrix von der Blende bis zum letzten Scheitel liegt sie bei
  z = −B/D hinter dem letzten Scheitel, Durchmesser D_Blende · det/D.
- Aperturblende: Ohne Vorgabe wird die Fläche gesucht, die einen achsnahen
  Strahl vom Achsenpunkt des Objekts zuerst begrenzt (kleinstes
  Verhältnis Apertur/Strahlhöhe).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .paraxial import (
    _index_table, cardinal_points, optical_range, paraxial_trace,
    surface_matrix, system_matrix, transfer,
)


def _matrix(system, wavelength, start, stop) -> np.ndarray:
    """Matrix vom Scheitel ``start`` bis zum Scheitel ``stop`` inkl. beider
    Flächen; erlaubt start == stop und reine Ebenen."""
    M = np.eye(2)
    for i in range(start, stop + 1):
        M = surface_matrix(system, i, wavelength) @ M
        if i < stop:
            M = transfer(system.entries[i].thickness) @ M
    return M


def _semi(system, i) -> float:
    ap = system.entries[i].surface.aperture
    return math.inf if ap is None else float(ap.a)


def find_aperture_stop(system, infinite: bool,
                       wavelength: float = 0.5876) -> int:
    """Index der Aperturblende (begrenzt den achsnahen Randstrahl zuerst)."""
    if infinite:
        ys, _ = paraxial_trace(system, 1.0, 0.0, wavelength)
    else:
        ys, _ = paraxial_trace(system, 0.0, 0.01, wavelength)
    best, ratio = None, math.inf
    # Fläche 0 ist bei endlichem Objekt die Objektebene, sonst darf sie
    # selbst die Blende sein
    for i in range(0 if infinite else 1, len(system) - 1):
        a = _semi(system, i)
        y = abs(ys[i + 1])
        if math.isfinite(a) and y > 0 and a / y < ratio:
            best, ratio = i, a / y
    if best is None:
        raise ValueError("Keine Fläche mit Apertur zwischen Objekt und Bild.")
    return best


@dataclass
class Pupils:
    """Lage und Größe von Blende und Pupillen; Längen in mm."""

    stop: int           # Index der Aperturblende
    stop_diameter: float
    z_stop: float
    z_ep: float         # Eintrittspupille
    d_ep: float
    z_xp: float         # Austrittspupille
    d_xp: float
    infinite: bool

    def __str__(self) -> str:
        return (f"Aperturblende: Fläche {self.stop}, "
                f"Ø {self.stop_diameter:.3f} mm bei z = {self.z_stop:.3f} mm\n"
                f"Eintrittspupille: Ø {self.d_ep:.3f} mm bei "
                f"z = {self.z_ep:.3f} mm\n"
                f"Austrittspupille: Ø {self.d_xp:.3f} mm bei "
                f"z = {self.z_xp:.3f} mm")


def pupils(system, infinite: bool = False, stop: int | None = None,
           wavelength: float = 0.5876) -> Pupils:
    """Ein- und Austrittspupille paraxial bestimmen.

    ``infinite``: Objekt im Unendlichen (sonst liegt es auf Fläche 0).
    ``stop``: Index der Aperturblende; Vorgabe: automatisch gesucht.
    """
    if stop is None:
        stop = find_aperture_stop(system, infinite, wavelength)
    z = system.surface_z()
    d_stop = 2.0 * _semi(system, stop)
    if not math.isfinite(d_stop):
        raise ValueError(f"Fläche {stop} hat keine Apertur.")
    A, B, _, _ = _matrix(system, wavelength, 0, stop).ravel()
    z_ep = z[0] + B / A
    d_ep = d_stop / abs(A)
    last = optical_range(system)[1]
    last = max(last, stop)
    M2 = _matrix(system, wavelength, stop, last)
    A2, B2, C2, D2 = M2.ravel()
    z_xp = z[last] - B2 / D2
    d_xp = d_stop * abs(np.linalg.det(M2) / D2)
    return Pupils(stop, d_stop, float(z[stop]), float(z_ep), float(d_ep),
                  float(z_xp), float(d_xp), infinite)


def _start_ray(pp: Pupils, k_pupil: float, field: float):
    """(y0, u0) an Fläche 0 für einen Strahl durch die relative
    Pupillenhöhe ``k_pupil`` (−1 … 1) vom Feldpunkt ``field`` (Höhe in mm
    bzw. Feldwinkel in Grad)."""
    r = pp.d_ep / 2.0
    if pp.infinite:
        u = math.tan(math.radians(field))
        return k_pupil * r - pp.z_ep * u, u
    u = (k_pupil * r - field) / pp.z_ep
    return field, u


@dataclass
class ParaxialRays:
    """Höhen von Rand- und Hauptstrahl an jeder Fläche."""

    names: list[str]
    z: np.ndarray
    semi_aperture: np.ndarray
    y_marginal: np.ndarray
    u_marginal: np.ndarray
    y_chief: np.ndarray
    u_chief: np.ndarray

    def __str__(self) -> str:
        lines = [f"{'#':>3} {'Fläche':<12} {'z':>9} {'Apertur/2':>10} "
                 f"{'y Rand':>9} {'y Haupt':>9}"]
        for i, nm in enumerate(self.names):
            a = self.semi_aperture[i]
            sa = "" if not math.isfinite(a) else f"{a:.3f}"
            lines.append(f"{i:>3} {nm[:12]:<12} {self.z[i]:>9.3f} {sa:>10} "
                         f"{self.y_marginal[i]:>9.4f} {self.y_chief[i]:>9.4f}")
        return "\n".join(lines)


def paraxial_rays(system, field: float, pp: Pupils | None = None,
                  infinite: bool = False,
                  wavelength: float = 0.5876) -> ParaxialRays:
    """Randstrahl (Achsenpunkt → Rand der Eintrittspupille) und Hauptstrahl
    (Feldpunkt → Mitte der Eintrittspupille) paraxial durchrechnen."""
    if pp is None:
        pp = pupils(system, infinite, wavelength=wavelength)
    ym, um = paraxial_trace(system, *_start_ray(pp, 1.0, 0.0), wavelength)
    yc, uc = paraxial_trace(system, *_start_ray(pp, 0.0, field), wavelength)
    n = len(system)
    return ParaxialRays([e.surface.name for e in system.entries],
                        system.surface_z(),
                        np.array([_semi(system, i) for i in range(n)]),
                        ym[1:], um[1:], yc[1:], uc[1:])


def vignetting(system, fields, pp: Pupils | None = None,
               infinite: bool = False,
               wavelength: float = 0.5876) -> np.ndarray:
    """Durchgelassener Anteil des meridionalen Pupillendurchmessers je Feld.

    Paraxial: ein Strahl durch die relative Pupillenhöhe k hat an Fläche i
    die Höhe y_Haupt + k · y_Rand. Er kommt durch, wenn das an allen
    Flächen innerhalb der Apertur liegt. 1 = keine Vignettierung.
    """
    if pp is None:
        pp = pupils(system, infinite, wavelength=wavelength)
    out = []
    for f in np.atleast_1d(fields):
        r = paraxial_rays(system, float(f), pp, wavelength=wavelength)
        lo, hi = -1.0, 1.0
        i0 = 0 if pp.infinite else 1
        for a, ym, yc in zip(r.semi_aperture[i0:-1], r.y_marginal[i0:-1],
                             r.y_chief[i0:-1]):
            if not math.isfinite(a) or ym == 0.0:
                continue
            k1, k2 = sorted(((-a - yc) / ym, (a - yc) / ym))
            k1, k2 = k1 - 1e-9, k2 + 1e-9
            lo, hi = max(lo, k1), min(hi, k2)
        out.append(max(0.0, hi - lo) / 2.0)
    return np.array(out)


@dataclass
class Aperture:
    """Öffnungskenngrößen; Wellenlänge der Rechnung in µm."""

    na_object: float     # n sin(u) objektseitig (0 bei unendlich)
    na_image: float      # n' sin(u') bildseitig
    f_number: float      # f'/D_EP (nur bei unendlichem Objekt, sonst nan)
    working_f_number: float  # 1/(2 NA_Bild)
    airy_radius: float   # 1,22 λ N_w in mm

    def __str__(self) -> str:
        k = ("" if math.isnan(self.f_number)
             else f"Blendenzahl {self.f_number:.2f}, ")
        return (f"NA Objekt {self.na_object:.4f}, NA Bild {self.na_image:.4f}"
                f"\n{k}wirksame Blendenzahl {self.working_f_number:.2f}\n"
                f"Airy-Radius {self.airy_radius * 1e3:.2f} µm")


def aperture_data(system, pp: Pupils | None = None, infinite: bool = False,
                  wavelength: float = 0.5876) -> Aperture:
    """Numerische Apertur, Blendenzahl und Radius des Beugungsscheibchens."""
    if pp is None:
        pp = pupils(system, infinite, wavelength=wavelength)
    n = _index_table(system, wavelength)
    y, u = paraxial_trace(system, *_start_ray(pp, 1.0, 0.0), wavelength)
    last = optical_range(system)[1]
    u_img = u[last + 1]
    n_img = n[last + 1]
    na_img = n_img * abs(math.sin(math.atan(u_img)))
    na_obj = 0.0 if pp.infinite else n[0] * abs(math.sin(math.atan(u[0])))
    fnum = math.nan
    if pp.infinite:
        fnum = abs(cardinal_points(system, wavelength).efl) / pp.d_ep
    nw = 1.0 / (2.0 * na_img) if na_img > 0 else math.inf
    return Aperture(na_obj, na_img, fnum, nw, 1.22 * wavelength * 1e-3 * nw)


def ray_through_pupil(pp: Pupils, field: float, px, py,
                      wavelengths=0.5876, field_index: int = 0):
    """Strahlbündel vom Feldpunkt durch Punkte der Eintrittspupille.

    ``px``, ``py``: relative Pupillenkoordinaten (−1 … 1, Arrays gleicher
    Länge). Feld: Objekthöhe in mm (Objekt auf Fläche 0) oder Feldwinkel
    in Grad (``pp.infinite``). Die Strahlen starten auf Fläche 0.
    Die Pupille wird paraxial getroffen (keine Strahlzielung).
    """
    from .rays import _with_wavelengths

    px = np.atleast_1d(np.asarray(px, dtype=float))
    py = np.atleast_1d(np.asarray(py, dtype=float))
    # knapp innerhalb des Rands, damit Randstrahlen die Blende passieren
    r = pp.d_ep / 2.0 * (1.0 - 1e-9)
    target = np.column_stack([px * r, py * r, np.full(len(px), pp.z_ep)])
    if pp.infinite:
        t = math.tan(math.radians(field))
        d = np.repeat(np.array([[0.0, t, 1.0]]), len(px), axis=0)
        p = target - d * pp.z_ep
    else:
        p = np.repeat(np.array([[0.0, field, 0.0]]), len(px), axis=0)
        d = target - p
    return _with_wavelengths(p, d, wavelengths, field_index)
