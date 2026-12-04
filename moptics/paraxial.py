"""Paraxiale Optik mit ABCD-Matrizen.

Konvention: Strahlvektor (y, u) mit Höhe y und geometrischem Winkel u
(rad, nicht mit n multipliziert). Damit lauten die Matrizen

- Übertrag:   T(d) = [[1, d], [0, 1]]
- Brechung:   B(r, n1, n2) = [[1, 0], [−(n2 − n1)/(n2 r), n1/n2]]
- dünne Linse: L(f) = [[1, 0], [−1/f, 1]]
- Spiegel:    S(r) = [[1, 0], [2/r, 1]]  (System wird „aufgefaltet", das
  Licht läuft nach dem Spiegel weiter in +z, n bleibt positiv)

Vorzeichen wie im Strahldurchgang: r > 0, wenn der Krümmungsmittelpunkt
in +z liegt. det(M) = n_ein/n_aus.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .surfaces import (
    KIND_CONIC, KIND_CONIC_MIRROR, KIND_FLAT, KIND_MIRROR, KIND_PLANE,
    KIND_SPHERICAL, KIND_THIN_LENS,
)


def transfer(d: float) -> np.ndarray:
    return np.array([[1.0, d], [0.0, 1.0]])


def refraction(radius: float, n1: float, n2: float) -> np.ndarray:
    c = 0.0 if (radius is None or not math.isfinite(radius)) else 1.0 / radius
    return np.array([[1.0, 0.0], [-(n2 - n1) * c / n2, n1 / n2]])


def thin_lens(f: float) -> np.ndarray:
    return np.array([[1.0, 0.0], [-1.0 / f, 1.0]])


def mirror(radius: float) -> np.ndarray:
    c = 0.0 if (radius is None or not math.isfinite(radius)) else 1.0 / radius
    return np.array([[1.0, 0.0], [2.0 * c, 1.0]])


def _check_axial(system) -> None:
    for e in system.entries:
        if any(e.tilt) or any(e.decenter):
            raise ValueError(
                "Paraxialrechnung nur für unverkippte, zentrierte Systeme.")


def _index_table(system, wavelength: float) -> list[float]:
    """n vor Fläche 0 und hinter jeder Fläche (Länge n_surf + 1)."""
    cs = system.compile(wavelength)
    return [float(v) for v in cs.n[:, 0]]


def surface_matrix(system, i: int, wavelength: float = 0.5876) -> np.ndarray:
    """ABCD-Matrix der Fläche i allein (ohne Übertrag)."""
    n = _index_table(system, wavelength)
    s = system.entries[i].surface
    k = s.kind
    if k in (KIND_SPHERICAL, KIND_CONIC, KIND_FLAT):
        return refraction(s.radius, n[i], n[i + 1])
    if k == KIND_THIN_LENS:
        return thin_lens(s.focal_length)
    if k in (KIND_MIRROR, KIND_CONIC_MIRROR):
        return mirror(s.radius)
    if k >= 8:
        raise ValueError("Gitter und ABCD-Flächen: Paraxialrechnung nur im "
                         "Kern (moptics.kern.paraxial).")
    return np.eye(2)


def optical_range(system) -> tuple[int, int]:
    """Erste und letzte Fläche mit Brechkraft (keine reinen Ebenen)."""
    idx = [i for i, e in enumerate(system.entries) if e.surface.kind != KIND_PLANE]
    if not idx:
        raise ValueError("System enthält keine optisch wirksame Fläche.")
    return idx[0], idx[-1]


def system_matrix(system, wavelength: float = 0.5876, start: int | None = None,
                  stop: int | None = None) -> np.ndarray:
    """Produkt der Matrizen vom Scheitel der Fläche ``start`` (einschließlich
    ihrer Brechung) bis zum Scheitel der Fläche ``stop`` (einschließlich).
    Vorgabe: erste bis letzte optisch wirksame Fläche."""
    _check_axial(system)
    if start is None or stop is None:
        a, b = optical_range(system)
        start = a if start is None else start
        stop = b if stop is None else stop
    M = np.eye(2)
    for i in range(start, stop + 1):
        M = surface_matrix(system, i, wavelength) @ M
        if i < stop:
            M = transfer(system.entries[i].thickness) @ M
    return M


@dataclass
class CardinalPoints:
    """Kardinalpunkte; Lagen relativ zum ersten (F, H, N) bzw. letzten
    Scheitel (F', H', N') des betrachteten Bereichs; positiv in +z."""

    efl: float          # f' (bildseitige Brennweite, H' → F')
    ffl_eff: float      # f  (objektseitige Brennweite, H → F), = −f' n/n'
    bfl: float          # Schnittweite: letzter Scheitel → F'
    ffl: float          # erster Scheitel → F (negativ, wenn davor)
    h: float            # erster Scheitel → H
    h_prime: float      # letzter Scheitel → H'
    n_front: float      # erster Scheitel → N
    n_back: float       # letzter Scheitel → N'
    power: float        # Brechkraft n'/f' in 1/mm
    n_object: float
    n_image: float
    start: int
    stop: int
    matrix: np.ndarray

    def __str__(self) -> str:
        return (f"EFL f' = {self.efl:.4f} mm, Brechkraft {1000 * self.power:.4f} dpt\n"
                f"BFL = {self.bfl:.4f} mm, FFL = {self.ffl:.4f} mm\n"
                f"H  = {self.h:+.4f} mm (ab Scheitel {self.start}), "
                f"H' = {self.h_prime:+.4f} mm (ab Scheitel {self.stop})\n"
                f"N  = {self.n_front:+.4f} mm, N' = {self.n_back:+.4f} mm")


def cardinal_points(system, wavelength: float = 0.5876, start: int | None = None,
                    stop: int | None = None) -> CardinalPoints:
    """Kardinalpunkte aus der Systemmatrix ((y, u)-Konvention)."""
    if start is None or stop is None:
        a, b = optical_range(system)
        start = a if start is None else start
        stop = b if stop is None else stop
    M = system_matrix(system, wavelength, start, stop)
    A, B, C, D = M[0, 0], M[0, 1], M[1, 0], M[1, 1]
    n = _index_table(system, wavelength)
    n1, n2 = n[start], n[stop + 1]
    if C == 0.0:
        raise ValueError("Afokales System: keine endlichen Brennpunkte.")
    efl = -1.0 / C
    f_front = (n1 / n2) / C
    bfl = -A / C
    ffl = D / C
    h_prime = bfl - efl
    h = ffl - f_front
    return CardinalPoints(efl, f_front, bfl, ffl, h, h_prime,
                          ffl + efl, bfl + f_front, n2 / efl, n1, n2, start, stop, M)


def system_matrix_compiled(cs, wl_index: int = 0, start: int | None = None,
                           stop: int | None = None
                           ) -> tuple[float, float, float, float]:
    """ABCD-Produkt direkt aus den Arrays eines :class:`CompiledSystem`.

    Für Zielfunktionen: kein Neuaufbau, keine Objektzugriffe, nur Skalare.
    ``wl_index`` ist die Spalte in ``cs.n``. Bereich wie :func:`system_matrix`
    (Vorgabe: erste bis letzte Fläche, die keine reine Ebene ist).
    Rückgabe (A, B, C, D).
    """
    kind = cs.kind
    if start is None or stop is None:
        idx = [i for i in range(cs.n_surf) if kind[i] != KIND_PLANE]
        if not idx:
            raise ValueError("System enthält keine optisch wirksame Fläche.")
        start = idx[0] if start is None else start
        stop = idx[-1] if stop is None else stop
    n = cs.n[:, wl_index]
    radius, focal, thickness = cs.radius, cs.focal, cs.thickness
    a, b, c, d = 1.0, 0.0, 0.0, 1.0
    for i in range(start, stop + 1):
        k = int(kind[i])
        # Flächenmatrix [[1, 0], [p, q]]
        if k == KIND_SPHERICAL or k == KIND_CONIC or k == KIND_FLAT:
            r = float(radius[i])
            curv = 1.0 / r if math.isfinite(r) else 0.0
            n1, n2 = float(n[i]), float(n[i + 1])
            p, q = -(n2 - n1) * curv / n2, n1 / n2
        elif k == KIND_THIN_LENS:
            p, q = -1.0 / float(focal[i]), 1.0
        elif k == KIND_MIRROR or k == KIND_CONIC_MIRROR:
            r = float(radius[i])
            p, q = (2.0 / r if math.isfinite(r) else 0.0), 1.0
        elif k >= 8:
            raise ValueError("Gitter und ABCD-Flächen: Paraxialrechnung nur "
                             "im Kern (moptics.kern.paraxial).")
        else:
            p, q = 0.0, 1.0
        c, d = p * a + q * c, p * b + q * d
        if i < stop:
            t = float(thickness[i])
            a, b = a + t * c, b + t * d
    return a, b, c, d


def efl_compiled(cs, wl_index: int = 0, start: int | None = None,
                 stop: int | None = None) -> float:
    """Bildseitige Brennweite f' = −1/C aus :func:`system_matrix_compiled`."""
    _, _, c, _ = system_matrix_compiled(cs, wl_index, start, stop)
    if c == 0.0:
        raise ValueError("Afokales System: keine endlichen Brennpunkte.")
    return -1.0 / c


def paraxial_trace(system, y0: float, u0: float, wavelength: float = 0.5876):
    """(y, u) hinter jeder Fläche; Start (y0, u0) vor Fläche 0. Liefert (y, u)
    als Arrays der Länge n_surf + 1 (Index 0 = Start)."""
    _check_axial(system)
    v = np.array([y0, u0])
    ys, us = [y0], [u0]
    for i, e in enumerate(system.entries):
        if i > 0:
            v = transfer(system.entries[i - 1].thickness) @ v
        v = surface_matrix(system, i, wavelength) @ v
        ys.append(v[0])
        us.append(v[1])
    return np.array(ys), np.array(us)


def image_distance(system, object_distance: float, wavelength: float = 0.5876,
                   start: int | None = None, stop: int | None = None) -> float:
    """Bildweite s' hinter dem letzten Scheitel für ein Objekt ``object_distance``
    vor dem ersten Scheitel (beide positiv in Lichtrichtung gemessen)."""
    M = system_matrix(system, wavelength, start, stop)
    A, B, C, D = M[0, 0], M[0, 1], M[1, 0], M[1, 1]
    s = object_distance
    return -(A * s + B) / (C * s + D)


def magnification(system, object_distance: float, wavelength: float = 0.5876,
                  start: int | None = None, stop: int | None = None) -> float:
    """Abbildungsmaßstab y'/y für ein Objekt in ``object_distance``."""
    M = system_matrix(system, wavelength, start, stop)
    A, C = M[0, 0], M[1, 0]
    return A + image_distance(system, object_distance, wavelength, start, stop) * C
