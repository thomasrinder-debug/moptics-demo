"""Kompiliertes System und der schnelle Strahldurchgang.

:class:`CompiledSystem` ist ein schlankes Zwischenformat aus numpy-Arrays
(je Fläche Typcode, Radius, Konik, Apertur, Dicke, Rotation, Dezentrierung,
vorab ausgewertete Brechzahlen). :func:`trace_compiled` ist der Hot-Loop:
er arbeitet nur auf diesen Arrays und auf vorab angelegten Puffern,
ohne Objektzugriffe, Materialaufrufe oder Fancy-Indexing je Fläche.
Gestoppte Strahlen werden eingefroren (maskierte Schreibzugriffe).

Interne Anordnung der Strahlen ist (3, N), damit jede Koordinate ein
zusammenhängendes Array ist; Ein- und Ausgabe sind (N, 3).

Die Struktur ist so gewählt, dass der Hot-Loop später durch einen
numba-Kernel ersetzt werden kann (reine Arrays rein, reine Arrays raus).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .surfaces import (
    AP_ANNULAR, AP_CIRCULAR, AP_NONE, AP_RECT,
    KIND_ABCD, KIND_CONIC, KIND_CONIC_MIRROR, KIND_COORD_BREAK, KIND_FLAT,
    KIND_GRATING, KIND_GRATING_MIRROR, KIND_MIRROR, KIND_PLANE,
    KIND_SPHERICAL, KIND_THIN_LENS,
)

_T_EPS = -1e-12
_FLIP = np.diag([1.0, 1.0, -1.0])


def _absolute_index(material, wl) -> np.ndarray:
    """Absolute Brechzahl: Katalogwerte (relativ zu Luft) mit n_Luft(λ) multipliziert."""
    n = np.asarray(material(wl), dtype=float)
    if getattr(material, "relative_to_air", False):
        from .materials import AIR
        n = n * np.asarray(AIR(wl), dtype=float)
    return n


@dataclass
class CompiledSystem:
    """Arrays je Fläche; Index = Reihenfolge im System.

    ``n[i_surface + 1, i_wavelength]`` ist die Brechzahl HINTER Fläche i,
    ``n[0]`` die des Mediums vor der ersten Fläche. Transformation von
    Fläche i−1 nach i: p_i = R[i] (p_{i−1} − t_i) mit
    t_i = (decenter[i], ±thickness[i−1]) (negativ nach einer Faltung).
    """

    kind: np.ndarray
    radius: np.ndarray
    conic: np.ndarray
    focal: np.ndarray
    ap_kind: np.ndarray
    ap_a: np.ndarray
    ap_b: np.ndarray
    thickness: np.ndarray
    R: np.ndarray            # (n_surf, 3, 3), Rotation inkl. Faltung
    decenter: np.ndarray     # (n_surf, 2)
    shift_only: np.ndarray   # (n_surf,) bool: R = I und keine Dezentrierung
    fold: np.ndarray         # (n_surf,) bool: hinter Fläche i läuft das Licht in −z
    wavelengths: np.ndarray  # (n_wl,)
    n: np.ndarray            # (n_surf + 1, n_wl)
    materials: list = field(default_factory=list)   # Medium hinter Fläche i
    ambient: object = None                           # Medium vor Fläche 0
    names: list = field(default_factory=list)
    # K7: je Fläche [dx, dy, ax, ay, az, order] vor/nach der Fläche,
    # after_mode 0 keine, 1 explizit, 2 Umkehrung, 3 before noch einmal
    before: np.ndarray | None = None
    after_mode: np.ndarray | None = None
    after: np.ndarray | None = None
    # K9a: je Fläche 8 Zusatzwerte (Gitter T, M; ABCD Ax … Dy)
    params: np.ndarray | None = None

    @property
    def has_placements(self) -> bool:
        """Koordinatenbrüche oder Kippen vor/nach Flächen (K7)?"""
        return bool(
            np.any(self.kind == KIND_COORD_BREAK)
            or (self.before is not None and np.any(self.before[:, :5]))
            or (self.after_mode is not None and np.any(self.after_mode)))

    def signs(self) -> np.ndarray:
        """Laufrichtung ±1 vor jeder Fläche (Länge n_surf + 1): wechselt
        nach jedem Spiegel ohne ``fold`` (Zemax-Schreibweise)."""
        sg = np.ones(self.n_surf + 1)
        for i in range(self.n_surf):
            mirror = self.kind[i] in (KIND_MIRROR, KIND_CONIC_MIRROR,
                                      KIND_GRATING_MIRROR)
            sg[i + 1] = -sg[i] if (mirror and not self.fold[i]) else sg[i]
        return sg

    @property
    def n_surf(self) -> int:
        return len(self.kind)

    @property
    def n_wl(self) -> int:
        return len(self.wavelengths)

    @property
    def is_rotational(self) -> bool:
        """Kein Kippen, kein Dezentrieren: schneller Pfad, nur z-Verschiebungen."""
        return bool(self.shift_only.all())

    def refresh_indices(self, index: int | None = None) -> None:
        """Brechzahlen neu auswerten (nur nötig, wenn ein Glas wechselt).

        ``index`` = Fläche, deren Material hinter ihr wechselte; None = alle.
        """
        wl = self.wavelengths
        if index is None:
            self.n[0] = _absolute_index(self.ambient, wl)
            for i, m in enumerate(self.materials):
                self.n[i + 1] = _absolute_index(m, wl)
        else:
            self.n[index + 1] = _absolute_index(self.materials[index], wl)

    def set_material(self, index: int, material) -> None:
        self.materials[index] = material
        self.refresh_indices(index)

    def t_vector(self, i: int) -> np.ndarray:
        """Verschiebung von Fläche i−1 nach i in den Koordinaten von i−1."""
        tz = float(self.thickness[i - 1])
        if self.fold[i - 1]:
            tz = -tz
        return np.array([self.decenter[i, 0], self.decenter[i, 1], tz])

    def step_pose(self, i: int):
        """Lage (G_s, g_s) von Fläche i im System von Fläche i−1 mit
        Dicke, Dezentrierung, Drehung und den K7-Lagen (wie der Kern)."""
        t = self.t_vector(i)
        Gs, gs = self.R[i].T, t
        if not self.has_placements:
            return Gs, gs
        G, g = np.eye(3), np.zeros(3)
        mode = int(self.after_mode[i - 1])
        if mode == 1:
            G, g = _compose((G, g), _placement_pose(self.after[i - 1]))
        elif mode == 2:
            G, g = _compose((G, g), _inverse(_placement_pose(self.before[i - 1])))
        elif mode == 3:
            G, g = _compose((G, g), _placement_pose(self.before[i - 1]))
        G, g = _compose((G, g), (Gs, gs))
        return _compose((G, g), _placement_pose(self.before[i]))

    def global_transforms(self):
        """Liste (G_i, g_i) mit p_global = G_i p_i + g_i (global = Fläche 0)."""
        G = np.eye(3)
        g = np.zeros(3)
        out = [(G, g)]
        for i in range(1, self.n_surf):
            Gs, gs = self.step_pose(i)
            g = G @ gs + g
            G = G @ Gs
            out.append((G, g))
        return out

    def surface_z(self) -> np.ndarray:
        """Scheitellagen auf der Achse (nur sinnvoll ohne Verkippung/Faltung)."""
        return np.array([g[2] for _, g in self.global_transforms()])


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _placement_pose(v):
    """[dx, dy, ax, ay, az, order] → (G, g) wie Placement::pose im Kern."""
    ax, ay, az = (math.radians(float(a)) for a in v[2:5])
    dv = np.array([float(v[0]), float(v[1]), 0.0])
    if float(v[5]) == 0.0:
        return _rx(ax) @ _ry(ay) @ _rz(az), dv
    G = _rz(az) @ _ry(ay) @ _rx(ax)
    return G, G @ dv


def _compose(a, b):
    return a[0] @ b[0], a[1] + a[0] @ b[1]


def _inverse(a):
    return a[0].T, -(a[0].T @ a[1])


class Workspace:
    """Vorab angelegte Puffer für N Strahlen (wiederverwendbar)."""

    def __init__(self, n: int):
        self.n = n
        f3 = lambda: np.empty((3, n))
        f1 = lambda: np.empty(n)
        b1 = lambda: np.empty(n, dtype=bool)
        self.P, self.D, self.H, self.D2, self.NRM, self.T3 = (f3() for _ in range(6))
        self.C1, self.C2, self.C3, self.DISC, self.T, self.T1, self.T2 = (
            f1() for _ in range(7))
        self.OPL, self.M, self.M2 = f1(), f1(), f1()
        self.ALIVE, self.OK, self.HIT, self.B1, self.B2 = (b1() for _ in range(5))
        self.STOP = np.empty(n, dtype=np.int64)




def _trace_compiled_kern(cs: CompiledSystem, p, d, wl_index=None, opl=None,
                         alive=None, keep_history: bool = False,
                         workspace: Workspace | None = None):
    """Wie :func:`trace_compiled`, aber im Rust-Kern (``workspace`` ohne
    Wirkung). In der Demo ist das die einzige Durchrechnung."""
    from . import kern
    return kern.trace(cs, p, d, wl_index, opl, alive, keep_history,
                      engine="kern").as_tuple()


trace_compiled = _trace_compiled_kern


def rms_spot_radius(p: np.ndarray, alive: np.ndarray) -> float:
    """RMS-Radius der lebenden Strahlen um ihren Schwerpunkt (x, y)."""
    q = p[alive, :2]
    if len(q) == 0:
        return math.inf
    q = q - q.mean(axis=0)
    return math.sqrt(np.mean(q[:, 0] ** 2 + q[:, 1] ** 2))
