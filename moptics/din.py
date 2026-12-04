"""Matrixmethode in der Konvention der Vorlesung (DIN 1335).

Strahlvektor (h, σ) mit Höhe h und Winkel σ nach DIN 1335 (gegen den
Uhrzeigersinn positiv). Gegenüber der internen (y, u)-Konvention von
:mod:`moptics.paraxial` ist das Winkelvorzeichen umgekehrt: σ = −u. Die
Matrizen lauten wie in der Formelsammlung zur Klausur:

- Translation:  T(l) = [[1, −l], [0, 1]]           (l > 0 in Lichtrichtung)
- Brechung:     B(r, n, n') = [[1, 0], [(n' − n)/(n' r), n/n']]
- dünne Linse:  L(f') = [[1, 0], [1/f', 1]]

Aus der Systemmatrix M = [[A, B], [C, D]] folgen (det M = n_E/n_A):

- Eintrittsseite: s_EF = −D/C, f = −(n_E/n_A)/C, s_EH = (n_E/n_A − D)/C,
  s_EK = (1 − D)/C (gemessen vom ersten Scheitel),
- Austrittsseite: s_AF' = A/C, f' = 1/C, s_AH' = (A − 1)/C,
  s_AK' = (A − n_E/n_A)/C (gemessen vom letzten Scheitel).

Die Umrechnung ist M_DIN = S M S mit S = diag(1, −1), also
[[A, −B], [−C, D]].
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .paraxial import _index_table, optical_range, system_matrix

_S = np.diag([1.0, -1.0])


def to_din(M) -> np.ndarray:
    """(y, u)-Matrix aus :mod:`moptics.paraxial` in die DIN-Form umrechnen."""
    return _S @ np.asarray(M, dtype=float) @ _S


def from_din(M) -> np.ndarray:
    """DIN-Matrix in die interne (y, u)-Form umrechnen (gleiche Formel)."""
    return _S @ np.asarray(M, dtype=float) @ _S


def din_transfer(l: float) -> np.ndarray:
    """Translationsmatrix T für den Abstand l."""
    return np.array([[1.0, -l], [0.0, 1.0]])


def din_refraction(r: float, n: float, n_prime: float) -> np.ndarray:
    """Brechungsmatrix B einer Kugelfläche (r = inf: Planfläche)."""
    c = 0.0 if not math.isfinite(r) else 1.0 / r
    return np.array([[1.0, 0.0], [(n_prime - n) * c / n_prime, n / n_prime]])


def din_thin_lens(f: float) -> np.ndarray:
    """Matrix L einer dünnen Linse mit der Brennweite f'."""
    return np.array([[1.0, 0.0], [1.0 / f, 1.0]])


@dataclass
class DinCardinal:
    """Kenngrößen nach der Formelsammlung; Längen in mm."""

    s_EF: float     # erster Scheitel → objektseitiger Brennpunkt F
    f: float        # objektseitige Brennweite
    s_EH: float     # erster Scheitel → Hauptpunkt H
    s_EK: float     # erster Scheitel → Knotenpunkt K
    s_AF: float     # letzter Scheitel → bildseitiger Brennpunkt F'
    f_prime: float  # bildseitige Brennweite f'
    s_AH: float     # letzter Scheitel → Hauptpunkt H'
    s_AK: float     # letzter Scheitel → Knotenpunkt K'
    matrix: np.ndarray

    def __str__(self) -> str:
        A, B, C, D = self.matrix.ravel()
        return (f"M = [[{A:.6g}, {B:.6g}], [{C:.6g}, {D:.6g}]]\n"
                f"f' = {self.f_prime:.4f} mm, f = {self.f:.4f} mm\n"
                f"s_EF = {self.s_EF:+.4f}, s_EH = {self.s_EH:+.4f}, "
                f"s_EK = {self.s_EK:+.4f} mm\n"
                f"s_AF' = {self.s_AF:+.4f}, s_AH' = {self.s_AH:+.4f}, "
                f"s_AK' = {self.s_AK:+.4f} mm")


def din_cardinal(M, n_E: float = 1.0, n_A: float = 1.0) -> DinCardinal:
    """Kenngrößen aus einer DIN-Systemmatrix (wie in der Formelsammlung)."""
    M = np.asarray(M, dtype=float)
    A, B, C, D = M[0, 0], M[0, 1], M[1, 0], M[1, 1]
    if C == 0.0:
        raise ValueError("C = 0: afokales System, keine Brennpunkte.")
    q = n_E / n_A
    return DinCardinal(-D / C, -q / C, (q - D) / C, (1.0 - D) / C,
                       A / C, 1.0 / C, (A - 1.0) / C, (A - q) / C, M)


def system_matrix_din(system, wavelength: float = 0.5876,
                      start: int | None = None,
                      stop: int | None = None) -> np.ndarray:
    """Systemmatrix eines :class:`OpticalSystem` in DIN-Form.

    Bereich wie :func:`moptics.paraxial.system_matrix` (Vorgabe: erste bis
    letzte optisch wirksame Fläche).
    """
    return to_din(system_matrix(system, wavelength, start, stop))


def cardinal_points_din(system, wavelength: float = 0.5876,
                        start: int | None = None,
                        stop: int | None = None) -> DinCardinal:
    """Kenngrößen eines Systems nach der Formelsammlung."""
    if start is None or stop is None:
        a, b = optical_range(system)
        start = a if start is None else start
        stop = b if stop is None else stop
    n = _index_table(system, wavelength)
    M = system_matrix_din(system, wavelength, start, stop)
    return din_cardinal(M, n[start], n[stop + 1])
