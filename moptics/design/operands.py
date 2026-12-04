"""Strahloperanden wie Zemax (Handbuch Kap. „Optimization Operands“).

Ein Operand verfolgt einen einzelnen Strahl, festgelegt durch das
normierte Feld (Hx, Hy), die normierte Pupille (Px, Py) und die
Wellenlänge (Index), und liest an einer Fläche ab:

======  ==============================================================
REAX    x des Auftreffpunkts im lokalen System der Fläche (mm)
REAY    y des Auftreffpunkts (mm)
REAZ    z des Auftreffpunkts (mm)
REAR    radialer Abstand des Auftreffpunkts von der Achse (mm)
RAID    Einfallswinkel an der Fläche gegen die Flächennormale (Grad)
RANG    Winkel des Strahls hinter der Fläche zur lokalen z-Achse (rad,
        wie Zemax)
RAGA    globaler Richtungskosinus x hinter der Fläche
RAGB    globaler Richtungskosinus y hinter der Fläche
RAGC    globaler Richtungskosinus z hinter der Fläche
DEFL    Ablenkung: Winkel zwischen Startrichtung und Richtung hinter der
        Fläche (Grad); nicht in Zemax, für Prismen und Spiegel
======  ==============================================================

Global heißt wie Zemax: bezogen auf Fläche 1 (Global Coordinate
Reference Surface). Rechnet mit dem Kern (``kern.launch``, ``kern.trace``
mit History, ``kern.global_vertices``); ohne Kern mit dem numpy-Weg der
Analysen. Ein Strahl, der die Fläche nicht erreicht (Totalreflexion,
vignettiert, verfehlt), liefert keinen Wert, sondern einen Grund.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .. import kern
from .i18n import Msg

# Name → (Klartext, Einheit)
RAY_OPERANDS = {
    "REAX": (Msg("operands.REAX"), "mm"),
    "REAY": (Msg("operands.REAY"), "mm"),
    "REAZ": (Msg("operands.REAZ"), "mm"),
    "REAR": (Msg("operands.REAR"), "mm"),
    "RAID": (Msg("operands.RAID"), "°"),
    "RANG": (Msg("operands.RANG"), "rad"),
    "RAGA": (Msg("operands.RAGA"), ""),
    "RAGB": (Msg("operands.RAGB"), ""),
    "RAGC": (Msg("operands.RAGC"), ""),
    "DEFL": (Msg("operands.DEFL"), "°"),
}


@dataclass(frozen=True)
class RayOperand:
    """Strahloperand: ``name`` aus :data:`RAY_OPERANDS`, ``surface``
    (Zeile; negativ = von hinten, −1 = Bildfläche), Strahl (hx, hy, px,
    py), ``wave`` (Index, None = Hauptwellenlänge)."""

    name: str
    surface: int = -1
    hx: float = 0.0
    hy: float = 0.0
    px: float = 0.0
    py: float = 0.0
    wave: int | None = None

    @property
    def label(self) -> str:
        return f"{self.name}"


@dataclass(frozen=True)
class OperandValue:
    value: float               # nan ohne Wert
    reason: str = ""           # Klartext, wenn kein Wert


class RayTracer:
    """Ein Modell, beliebig viele Einzelstrahlen. Baut den Strahlstart
    einmal (Kern-Setup bzw. Eintrittspupille)."""

    def __init__(self, model):
        from .analyses import _Launcher, kern_k3
        if not model.ok:
            raise ValueError(Msg("operands.no_model"))
        self.model = model
        self.use_kern = kern_k3()
        self.launcher = _Launcher(model, self.use_kern)
        cs = model.compiled
        self.n = cs.n_surf
        gv = kern.global_vertices(cs, 0)
        self.R = [np.asarray(v.rotation, dtype=float) for v in gv]
        self.o = [np.asarray(v.offset, dtype=float) for v in gv]
        k = 1 if self.n > 1 else 0             # Bezug wie Zemax: Fläche 1
        self.R_ref, self.o_ref = self.R[k], self.o[k]

    def _launch(self, hx, hy, px, py, wl):
        la = self.launcher
        if self.use_kern:
            return kern.launch(la.ks, la.st, np.array([hx], float),
                               np.array([hy], float), np.array([px], float),
                               np.array([py], float), wl)
        # numpy: Feld als Bruchteil des größten Felds (nur y wie die
        # Analysen), Pupille paraxial
        f = hy * la.max_field
        old = la.fields
        la.fields = [f]
        try:
            return la.rays(0, [px], [py], wl)
        finally:
            la.fields = old

    def trace(self, op: RayOperand):
        wl = self.model.primary if op.wave is None else int(op.wave)
        if not 0 <= wl < len(self.model.wavelengths):
            raise ValueError(Msg("operands.wave_range", wave=wl + 1))
        p, d, ok = self._launch(op.hx, op.hy, op.px, op.py, wl)
        if not bool(np.asarray(ok)[0]):
            return None, d, Msg("operands.launch_failed")
        res = self.launcher.trace(p, d, wl, history=True)
        return res, np.asarray(d, float)[0], None

    def evaluate(self, op: RayOperand) -> OperandValue:
        if op.name not in RAY_OPERANDS:
            raise ValueError(Msg("operands.unknown", name=op.name))
        i = op.surface if op.surface >= 0 else self.n + op.surface
        if not 0 <= i < self.n:
            raise ValueError(Msg("operands.surface_range", surface=i))
        res, d0, why = self.trace(op)
        if res is None:
            return OperandValue(math.nan, str(why))
        stop = int(res.stopped_at[0])
        # An der Fläche, an der der Strahl endet (z. B. Totalreflexion),
        # gibt es noch Auftreffpunkt und Einfallswinkel, aber keine
        # Richtung dahinter.
        at_stop_ok = op.name in ("REAX", "REAY", "REAZ", "REAR", "RAID")
        if not bool(res.alive[0]) and 0 <= stop and (
                stop < i or (stop == i and not at_stop_ok)):
            return OperandValue(math.nan, _status(res))
        h = np.asarray(res.history, dtype=float)[:, 0, :]   # (n, 3) global
        hit = h[i]
        if not np.all(np.isfinite(hit)):
            return OperandValue(math.nan, _status(res))
        d_in = _direction(h, i, -1, d0)
        d_out = _direction(h, i, +1, d_in)
        loc = self.R[i].T @ (hit - self.o[i])
        name = op.name
        if name == "REAX":
            v = loc[0]
        elif name == "REAY":
            v = loc[1]
        elif name == "REAZ":
            v = loc[2]
        elif name == "REAR":
            v = math.hypot(loc[0], loc[1])
        elif name == "RAID":
            nrm = self.R[i] @ self._normal(i, loc[0], loc[1])
            c = abs(float(np.clip(d_in @ nrm, -1.0, 1.0)))
            v = math.degrees(math.acos(c))
        elif name == "RANG":
            dl = self.R[i].T @ d_out
            v = math.atan2(math.hypot(dl[0], dl[1]), dl[2])
        elif name in ("RAGA", "RAGB", "RAGC"):
            g = self.R_ref.T @ d_out
            v = g["RAGA RAGB RAGC".split().index(name)]
        else:                                           # DEFL
            d_start = d0 / np.linalg.norm(d0)
            d_start = self.R[0] @ d_start
            c = float(np.clip(d_start @ d_out, -1.0, 1.0))
            v = math.degrees(math.acos(c))
        return OperandValue(float(v))

    def _normal(self, i: int, x: float, y: float) -> np.ndarray:
        """Normale der Fläche i im lokalen System (z-Komponente > 0)."""
        surf = self.model.system.entries[i].surface
        if type(surf).__name__ in ("ThinLens", "Plane"):
            return np.array([0.0, 0.0, 1.0])
        h = 1e-6 * max(1.0, abs(x), abs(y))

        def z(a, b):
            return float(np.nan_to_num(np.asarray(
                surf.sag_grid(np.array([a]), np.array([b])))[0]))
        gx = (z(x + h, y) - z(x - h, y)) / (2 * h)
        gy = (z(x, y + h) - z(x, y - h)) / (2 * h)
        n = np.array([-gx, -gy, 1.0])
        return n / np.linalg.norm(n)


def _status(res) -> str:
    try:
        return res.status_text(0)
    except Exception:  # noqa: BLE001
        return str(Msg("operands.ray_failed"))


def _direction(h: np.ndarray, i: int, step: int, fallback) -> np.ndarray:
    """Richtung des Strahls an Fläche i aus der History: ``step`` −1 vor,
    +1 hinter der Fläche (nächster Punkt mit Abstand)."""
    j = i + step
    while 0 <= j < len(h):
        if np.all(np.isfinite(h[j])):
            v = (h[j] - h[i]) * step
            n = np.linalg.norm(v)
            if n > 1e-9:
                return v / n
        j += step
    f = np.asarray(fallback, dtype=float)
    return f / np.linalg.norm(f)


def evaluate(model, op: RayOperand) -> OperandValue:
    """Einen Operanden für ein Modell auswerten."""
    return RayTracer(model).evaluate(op)


__all__ = ["OperandValue", "RAY_OPERANDS", "RayOperand", "RayTracer",
           "evaluate"]
