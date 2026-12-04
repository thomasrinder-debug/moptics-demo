"""Globale Koordinaten der Flächen wie Zemax (ohne Qt).

Jede Zeile hat ein Koordinatensystem: Ursprung ``o`` (Scheitel) und
Drehmatrix ``R``, deren Spalten die lokalen Achsen x̂, ŷ, ẑ in globalen
Koordinaten sind; ein lokaler Punkt l liegt global bei g = o + R·l (Zemax
„Global Vertex“, Handbuch S. 272). Bezug ist Fläche 1 (Zemax-Vorgabe der
Global Coordinate Reference Surface).

Ablauf je Zeile (Zemax S. 84 ff., 293):

1. Weiter um die Dicke der vorigen Zeile entlang deren z-Achse (nach dem
   „after“ der vorigen Zeile).
2. Coordinate Break bzw. Tilt/Decenter „before“: Order 0 erst Decenter
   X/Y, dann Tilt um x, neues y, neues z; Order 1 erst Tilt um z, neues y,
   neues x, dann Decenter. Das Ergebnis ist das System der Fläche (beim CB
   enthält es dessen Transformation).
3. Tilt/Decenter „after“ (nur Flächen mit Reiter Tilt/Decenter).

Spiegel ändern das Koordinatensystem nicht; hinter ihnen sind die Dicken
negativ (Licht läuft in −z).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .document import TiltDecenter


def _rx(a: float) -> np.ndarray:
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _ry(a: float) -> np.ndarray:
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rz(a: float) -> np.ndarray:
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def apply(R: np.ndarray, o: np.ndarray,
          td: TiltDecenter) -> tuple[np.ndarray, np.ndarray]:
    """Koordinatensystem (R, o) um ``td`` weiterführen."""
    d = np.array([td.decenter_x, td.decenter_y, 0.0])
    if td.order == 0:
        o = o + R @ d
        R = R @ _rx(td.tilt_x) @ _ry(td.tilt_y) @ _rz(td.tilt_z)
    else:
        R = R @ _rz(td.tilt_z) @ _ry(td.tilt_y) @ _rx(td.tilt_x)
        o = o + R @ d
    return R, o


@dataclass(frozen=True)
class Frame:
    """Koordinatensystem einer Zeile: Scheitel ``o``, Achsen ``R``
    (Spalten); ``R_after``, ``o_after``: nach „after“, von dort läuft die
    Dicke. ``direction``: +1 oder −1, Laufrichtung des Lichts entlang z
    hinter der Fläche (−1 nach einer ungeraden Zahl von Spiegeln)."""

    o: np.ndarray
    R: np.ndarray
    o_after: np.ndarray
    R_after: np.ndarray
    direction: int


def frames(rows, resolved, object_reference: float = 10.0,
           reference: int = 1) -> list[Frame]:
    """Koordinatensysteme aller Zeilen, Fläche ``reference`` im Ursprung
    (Vorgabe 1 wie Zemax; 0 = System der Strahldurchrechnung).

    ``rows``: Zeilen des Dokuments; ``resolved``: Ergebnis von
    :func:`moptics.design.solve.resolve` (Dicken, Tilts). Bei unendlichem
    Objekt steht OBJ im Abstand ``object_reference`` vor Fläche 1.
    """
    out: list[Frame] = []
    R = np.eye(3)
    o = np.zeros(3)
    direction = 1
    zero = TiltDecenter()
    for i, r in enumerate(rows):
        if i > 0:
            t = resolved.values[rows[i - 1].id]["thickness"]
            if i == 1 and math.isinf(t):
                t = object_reference
            o = o + R @ np.array([0.0, 0.0, t])
        before, after = resolved.tilts.get(r.id, (zero, zero))
        R, o = apply(R, o, before)
        Rs, os_ = R.copy(), o.copy()
        R, o = apply(R, o, after)
        if r.is_mirror:
            direction = -direction
        out.append(Frame(os_, Rs, o.copy(), R.copy(), direction))
    # Bezug: Fläche 1 (bzw. 0, wenn es nur OBJ und IMA gibt)
    k = min(reference, len(out) - 1)
    R0, o0 = out[k].R, out[k].o
    T = R0.T
    return [Frame(T @ (f.o - o0), T @ f.R, T @ (f.o_after - o0),
                  T @ f.R_after, f.direction) for f in out]


def relative(a: Frame, b: Frame) -> tuple[np.ndarray, np.ndarray]:
    """Übergang vom Scheitelsystem a ins Scheitelsystem b: p_b = Rrel·(p_a
    − t) mit t in Koordinaten von a (Konvention von
    :class:`moptics.compiled.CompiledSystem`; „after“ von a steckt darin)."""
    Rrel = b.R.T @ a.R
    t = a.R.T @ (b.o - a.o)
    return Rrel, t


def euler_zyx(M: np.ndarray) -> tuple[float, float, float]:
    """Winkel (ax, ay, az) in Grad mit M = Rz(az)·Ry(ay)·Rx(ax)."""
    sy = -M[2, 0]
    sy = max(-1.0, min(1.0, sy))
    ay = math.asin(sy)
    if abs(math.cos(ay)) > 1e-12:
        ax = math.atan2(M[2, 1], M[2, 2])
        az = math.atan2(M[1, 0], M[0, 0])
    else:                                    # Kardanblockade
        ax = math.atan2(-M[1, 2], M[1, 1])
        az = 0.0
    return math.degrees(ax), math.degrees(ay), math.degrees(az)


def is_coaxial(resolved) -> bool:
    return not resolved.tilted


__all__ = ["Frame", "apply", "euler_zyx", "frames", "is_coaxial",
           "relative"]
