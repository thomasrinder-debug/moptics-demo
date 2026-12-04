"""Sequentielles optisches System.

Ein :class:`OpticalSystem` ist eine Liste von Einträgen (Fläche, Dicke bis
zur nächsten Fläche, Medium HINTER der Fläche, Verkippung, Dezentrierung,
Faltung). Index = Reihenfolge; Objekt- und Bildebene fügt der Nutzer
explizit hinzu (die Matlab-Toolbox stellte automatisch eine Objektebene
voran, das wird hier nicht nachgebaut).

``trace`` kompiliert das System (:mod:`moptics.compiled`) und cached das
Ergebnis, solange sich nichts ändert.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .compiled import CompiledSystem, Workspace, trace_compiled
from .materials import AIR, Material
from .rays import RayBundle
from .surfaces import (
    AP_NONE, KIND_COORD_BREAK, KIND_PLANE, Surface,
)


def Rx(a: float) -> np.ndarray:
    """Drehmatrix um x (Winkel in rad), wie Rx in den dev-Skripten."""
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def Ry(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def Rz(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def rotation_zyx(ax: float, ay: float, az: float) -> np.ndarray:
    """Rzyx = Rz(az) Ry(ay) Rx(ax), Winkel in Grad."""
    return Rz(math.radians(az)) @ Ry(math.radians(ay)) @ Rx(math.radians(ax))


@dataclass(frozen=True)
class Placement:
    """Dezentrieren und Kippen vor oder nach einer Fläche wie im Zemax-Reiter
    Tilt/Decenter (K7). Winkel in Grad, ``order`` wie
    :class:`~moptics.surfaces.CoordinateBreak`."""

    decenter: tuple = (0.0, 0.0)
    tilt: tuple = (0.0, 0.0, 0.0)
    order: int = 0

    def __post_init__(self):
        object.__setattr__(self, "decenter",
                           tuple(float(v) for v in self.decenter))
        object.__setattr__(self, "tilt", tuple(float(v) for v in self.tilt))
        if len(self.decenter) != 2 or len(self.tilt) != 3:
            raise ValueError("decenter braucht 2, tilt 3 Werte.")
        if self.order not in (0, 1):
            raise ValueError("order muss 0 oder 1 sein.")

    def values(self) -> list:
        """[dx, dy, ax, ay, az, order] für den Kern."""
        return [*self.decenter, *self.tilt, float(self.order)]


AFTER_MODES = {None: 0, "explicit": 1, "reverse": 2, "pickup": 3}


@dataclass
class Entry:
    """Ein Eintrag des Systems."""

    surface: Surface
    thickness: float = 0.0
    material: Material = AIR
    tilt: tuple = (0.0, 0.0, 0.0)
    decenter: tuple = (0.0, 0.0)
    fold: bool = False
    before: Placement | None = None
    after: object = None     # None, Placement, "reverse", "pickup"

    @property
    def name(self) -> str:
        return self.surface.name

    @property
    def is_shift_only(self) -> bool:
        return (not any(self.tilt)) and (not any(self.decenter))

    def rotation(self) -> np.ndarray:
        """R von Fläche i−1 nach i: p_i = R (p_{i−1} − t). Verkippung des
        eigenen Systems um (ax, ay, az) in Grad → R = Rzyxᵀ (wie inv(M) in
        SeqOpticalBench.getTransformation)."""
        if not any(self.tilt):
            return np.eye(3)
        return rotation_zyx(*self.tilt).T


class OpticalSystem:
    """Sequentielles System aus Flächen."""

    def __init__(self, name: str = "System", ambient: Material = AIR):
        self.name = name
        self.ambient = ambient          # Medium vor der ersten Fläche
        self.entries: list[Entry] = []
        self._version = 0
        self._compiled_cache: dict = {}
        self._workspace: Workspace | None = None

    # --- Aufbau --------------------------------------------------------------
    def add(self, surface: Surface, thickness: float = 0.0,
            material: Material | None = None, tilt=(0.0, 0.0, 0.0),
            decenter=(0.0, 0.0), fold: bool = False, before=None,
            after=None) -> "OpticalSystem":
        """Fläche anhängen.

        ``thickness``: Abstand zum Scheitel der nächsten Fläche entlang der
        lokalen z-Achse (bei ``fold=True`` entlang der neuen Lichtrichtung
        −z). ``material``: Medium hinter der Fläche; Vorgabe = Medium der
        vorigen Fläche (erste Fläche: ``ambient``). ``tilt`` (Grad) und
        ``decenter`` (dx, dy) verkippen/verschieben DIESE Fläche gegenüber
        der vorigen; die Folgeflächen folgen dem verkippten System.
        ``fold=True`` nach einem Spiegel: die nächste Fläche liegt in
        Lichtrichtung, ihr lokales +z zeigt in die neue Lichtrichtung.

        K7 (wie Zemax, rechnet nur im Kern): ``before`` (:class:`Placement`)
        kippt/dezentriert die Fläche nach der Dicke der vorigen; ``after``
        ist ``None``, ein :class:`Placement`, ``"reverse"`` (genaue
        Umkehrung von ``before``) oder ``"pickup"`` (``before`` noch
        einmal). Die Dicke gilt danach entlang des lokalen z. Spiegel ohne
        ``fold``: Dicken danach negativ (Zemax). Ein
        :class:`~moptics.surfaces.CoordinateBreak` übernimmt das Medium
        der Vorfläche.
        """
        prev = self.entries[-1].material if self.entries else self.ambient
        is_cb = surface.kind == KIND_COORD_BREAK
        if is_cb:
            if material is not None and material is not prev:
                raise ValueError("Ein Koordinatenbruch trennt keine Medien.")
            if (fold or before is not None or after is not None
                    or any(tilt) or any(decenter)):
                raise ValueError("Ein Koordinatenbruch hat nur seine eigenen "
                                 "Parameter (kein tilt, decenter, fold, "
                                 "before, after).")
        if material is None:
            material = prev
        if fold and not surface.reflective:
            raise ValueError("fold=True ist nur nach einem Spiegel sinnvoll.")
        if before is not None and not isinstance(before, Placement):
            raise TypeError("before muss ein Placement sein.")
        if not (after is None or isinstance(after, Placement)
                or after in ("reverse", "pickup")):
            raise ValueError("after: None, Placement, 'reverse' oder 'pickup'.")
        if fold and (before is not None or after is not None):
            raise ValueError("fold und before/after nicht zusammen verwenden.")
        self.entries.append(Entry(surface, float(thickness), material,
                                  tuple(float(a) for a in tilt),
                                  tuple(float(a) for a in decenter), bool(fold),
                                  before, after))
        self._touch()
        return self

    def _touch(self) -> None:
        self._version += 1
        self._compiled_cache.clear()

    def __len__(self) -> int:
        return len(self.entries)

    def __getitem__(self, i: int) -> Entry:
        return self.entries[i]

    @property
    def surfaces(self) -> list[Surface]:
        return [e.surface for e in self.entries]

    def find_surface(self, name: str) -> int:
        """Index der ersten Fläche mit diesem Namen."""
        for i, e in enumerate(self.entries):
            if e.surface.name == name:
                return i
        raise KeyError(f"Keine Fläche {name!r} im System {self.name!r}.")

    def set_thickness(self, i: int, t: float) -> None:
        self.entries[i].thickness = float(t)
        for cs in self._compiled_cache.values():
            cs.thickness[i] = float(t)

    def set_material(self, i: int, material: Material) -> None:
        self.entries[i].material = material
        self._touch()

    def set_radius(self, i: int, r: float) -> None:
        self.entries[i].surface.radius = float(r)
        self._touch()

    @property
    def is_rotational(self) -> bool:
        return all(e.is_shift_only and not e.fold and e.before is None
                   and e.after is None
                   and e.surface.kind != KIND_COORD_BREAK
                   and e.surface.kind < 8      # Gitter, ABCD (K9a)
                   for e in self.entries)

    def surface_z(self) -> np.ndarray:
        """Scheitellagen auf der Achse (bezogen auf die erste Fläche)."""
        return self.compile().surface_z()

    def global_transforms(self):
        """Kumulierte (R, t) je Fläche: p_local = R (p_global − t)."""
        return [(G.T, g) for G, g in self.compile().global_transforms()]

    # --- Kompilieren -----------------------------------------------------------
    def compile(self, wavelengths=0.5876) -> CompiledSystem:
        """Schlankes Array-Format für den Hot-Loop; je Wellenlängensatz gecacht."""
        wls = np.atleast_1d(np.asarray(wavelengths, dtype=float)).ravel()
        key = tuple(wls.tolist())
        cs = self._compiled_cache.get(key)
        if cs is not None:
            return cs
        n = len(self.entries)
        kind = np.zeros(n, dtype=np.int64)
        radius = np.full(n, math.inf)
        conic = np.zeros(n)
        focal = np.full(n, math.inf)
        ap_kind = np.zeros(n, dtype=np.int64)
        ap_a = np.zeros(n)
        ap_b = np.zeros(n)
        thickness = np.zeros(n)
        R = np.zeros((n, 3, 3))
        decenter = np.zeros((n, 2))
        shift_only = np.ones(n, dtype=bool)
        fold = np.zeros(n, dtype=bool)
        before = np.zeros((n, 6))
        after_mode = np.zeros(n, dtype=np.int64)
        after = np.zeros((n, 6))
        params = np.zeros((n, 8))
        for i, e in enumerate(self.entries):
            s = e.surface
            if s.kind == KIND_COORD_BREAK:
                before[i] = [*s.decenter, *s.tilt, float(s.order)]
            elif e.before is not None:
                before[i] = e.before.values()
            if isinstance(e.after, Placement):
                after_mode[i] = 1
                after[i] = e.after.values()
            elif e.after is not None:
                after_mode[i] = AFTER_MODES[e.after]
            s = e.surface
            kind[i] = s.kind
            radius[i] = s.radius
            conic[i] = s.conic
            focal[i] = s.focal_length
            params[i] = s.params
            if s.aperture is not None:
                ap_kind[i] = s.aperture.kind
                ap_a[i] = s.aperture.a
                ap_b[i] = s.aperture.b
            thickness[i] = e.thickness
            decenter[i] = e.decenter
            fold[i] = e.fold
            Ri = e.rotation()
            if i > 0 and self.entries[i - 1].fold:
                Ri = Ri @ np.diag([1.0, 1.0, -1.0])
            R[i] = Ri
            shift_only[i] = e.is_shift_only and not (i > 0 and self.entries[i - 1].fold)
        R[0] = np.eye(3)
        cs = CompiledSystem(kind, radius, conic, focal, ap_kind, ap_a, ap_b, thickness,
                            R, decenter, shift_only, fold, wls,
                            np.empty((n + 1, len(wls))),
                            [e.material for e in self.entries], self.ambient,
                            [e.surface.name for e in self.entries],
                            before=before, after_mode=after_mode, after=after,
                            params=params)
        cs.refresh_indices()
        self._compiled_cache[key] = cs
        return cs

    # --- Strahldurchgang ----------------------------------------------------------
    def trace(self, bundle: RayBundle, keep_history: bool = False):
        """Bündel durch das System rechnen.

        Rückgabe: neues Bündel (p, d in den Koordinaten der zuletzt erreichten
        Fläche) bzw. mit ``keep_history`` ``(bundle, history)``; ``history``
        hat die Form (n_surfaces, N, 3) in globalen Koordinaten, nan für
        gestoppte Strahlen.
        """
        cs = self.compile(bundle.wavelengths)
        if self._workspace is None or self._workspace.n != len(bundle):
            self._workspace = Workspace(len(bundle))
        p, d, opl, alive, stopped, hist = trace_compiled(
            cs, bundle.p, bundle.d, bundle.wl_index, bundle.opl, bundle.alive,
            keep_history, self._workspace)
        out = RayBundle(p, d, bundle.wavelength, alive, stopped, opl, bundle.field)
        return (out, hist) if keep_history else out

    # --- Darstellung ----------------------------------------------------------------
    def __repr__(self) -> str:
        lines = [f"OpticalSystem {self.name!r} ({len(self.entries)} Flächen, "
                 f"vor der ersten: {self.ambient.name})"]
        lines.append(f"{'#':>3} {'Name':<14} {'Typ':<12} {'Radius':>10} {'K':>7} "
                     f"{'f':>8} {'Apertur':>10} {'Dicke':>10} {'Medium':<12} Lage")
        for i, e in enumerate(self.entries):
            s = e.surface
            r = "inf" if not math.isfinite(s.radius) else f"{s.radius:.4f}"
            f = "" if not math.isfinite(s.focal_length) else f"{s.focal_length:.3f}"
            k = "" if s.conic == 0.0 else f"{s.conic:.3f}"
            ap = "" if s.aperture is None else f"{2 * s.aperture.a:.3f}"
            extra = []
            if any(e.tilt):
                extra.append(f"tilt={e.tilt}")
            if any(e.decenter):
                extra.append(f"dec={e.decenter}")
            if e.fold:
                extra.append("fold")
            lines.append(f"{i:>3} {s.name[:14]:<14} {type(s).__name__:<12} {r:>10} "
                         f"{k:>7} {f:>8} {ap:>10} {e.thickness:>10.4f} "
                         f"{e.material.name[:12]:<12} {' '.join(extra)}")
        return "\n".join(lines)
