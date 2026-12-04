"""Strahlenbündel und Fabriken.

Ein :class:`RayBundle` hält Orte ``p`` (N, 3), Richtungen ``d`` (N, 3,
Einheitsvektoren), ``wavelength`` (N,) in µm, ``alive`` (N,) bool,
``stopped_at`` (N,) int (Index der Fläche, die den Strahl gestoppt hat, −1
sonst), ``opl`` (N,) optische Weglänge und ``field`` (N,) int zur Gruppierung
mehrerer Feldpunkte in einem Bündel. Jeder Strahl trägt seine eigene
Wellenlänge, polychromatische Rechnungen laufen in einem Durchlauf.
"""

from __future__ import annotations

import math
from typing import Sequence

import numpy as np

_PATTERNS = ("hexapolar", "grid", "fan_y", "fan_x", "random")


class RayBundle:
    """Strahlenbündel als Struktur aus numpy-Arrays."""

    __slots__ = ("p", "d", "wavelength", "alive", "stopped_at", "opl", "field",
                 "wavelengths", "wl_index")

    def __init__(self, p, d, wavelength=0.5876, alive=None, stopped_at=None,
                 opl=None, field=None):
        self.p = np.ascontiguousarray(p, dtype=float).reshape(-1, 3)
        n = len(self.p)
        d = np.ascontiguousarray(d, dtype=float).reshape(-1, 3)
        if len(d) == 1 and n > 1:
            d = np.repeat(d, n, axis=0)
        self.d = d / np.linalg.norm(d, axis=1, keepdims=True)
        wl = np.asarray(wavelength, dtype=float)
        self.wavelength = np.broadcast_to(wl, (n,)).copy()
        self.alive = (np.ones(n, dtype=bool) if alive is None
                      else np.asarray(alive, dtype=bool).copy())
        self.stopped_at = (np.full(n, -1, dtype=np.int64) if stopped_at is None
                           else np.asarray(stopped_at, dtype=np.int64).copy())
        self.opl = (np.zeros(n) if opl is None else np.asarray(opl, dtype=float).copy())
        self.field = (np.zeros(n, dtype=np.int64) if field is None
                      else np.broadcast_to(np.asarray(field, dtype=np.int64),
                                           (n,)).copy())
        self._index_wavelengths()

    def _index_wavelengths(self) -> None:
        """Eindeutige Wellenlängen und Index je Strahl (einmal je Bündel)."""
        self.wavelengths, self.wl_index = np.unique(self.wavelength,
                                                    return_inverse=True)
        self.wl_index = np.ascontiguousarray(self.wl_index.reshape(-1), dtype=np.int64)

    # --- Grundfunktionen ----------------------------------------------------
    def __len__(self) -> int:
        return len(self.p)

    @property
    def alive_count(self) -> int:
        return int(np.count_nonzero(self.alive))

    def copy(self) -> "RayBundle":
        return RayBundle(self.p, self.d, self.wavelength, self.alive,
                         self.stopped_at, self.opl, self.field)

    def select(self, mask) -> "RayBundle":
        """Teilbündel nach bool-Maske oder Indexarray."""
        mask = np.asarray(mask)
        return RayBundle(self.p[mask], self.d[mask], self.wavelength[mask],
                         self.alive[mask], self.stopped_at[mask], self.opl[mask],
                         self.field[mask])

    def alive_part(self) -> "RayBundle":
        return self.select(self.alive)

    def transform(self, R, t) -> "RayBundle":
        """p' = R (p − t), d' = R d (lib/transformMzpd.m); liefert neues Bündel."""
        R = np.asarray(R, dtype=float)
        t = np.asarray(t, dtype=float).reshape(3)
        out = self.copy()
        out.p = (self.p - t) @ R.T
        out.d = self.d @ R.T
        return out

    def __repr__(self) -> str:
        wl = ", ".join(f"{w:g}" for w in self.wavelengths[:6])
        if len(self.wavelengths) > 6:
            wl += ", …"
        return (f"RayBundle(N={len(self)}, alive={self.alive_count}, "
                f"wavelengths=[{wl}] µm, fields={len(np.unique(self.field))})")

    # --- Spotkennzahlen auf dem lebenden Teil ----------------------------------
    def _groups(self, per_wavelength: bool):
        if per_wavelength:
            return [(w, self.alive & (self.wavelength == w)) for w in self.wavelengths]
        return [(None, self.alive)]

    def centroid(self, per_wavelength: bool = False):
        """Schwerpunkt (x, y, z) der lebenden Strahlen; je Wellenlänge: Array (k, 3)."""
        res = [self.p[m].mean(axis=0) if m.any() else np.full(3, np.nan)
               for _, m in self._groups(per_wavelength)]
        return np.array(res) if per_wavelength else res[0]

    def _radii(self, mask):
        q = self.p[mask, :2]
        if len(q) == 0:
            return np.array([])
        return np.hypot(*(q - q.mean(axis=0)).T)

    def rms_radius(self, per_wavelength: bool = False):
        """RMS-Spotradius um den Schwerpunkt (in x, y)."""
        res = []
        for _, m in self._groups(per_wavelength):
            r = self._radii(m)
            res.append(math.sqrt(np.mean(r * r)) if r.size else math.nan)
        return np.array(res) if per_wavelength else res[0]

    def max_radius(self, per_wavelength: bool = False):
        """Größter Abstand vom Schwerpunkt (Matlab maxFlatSpotRadius)."""
        res = []
        for _, m in self._groups(per_wavelength):
            r = self._radii(m)
            res.append(float(r.max()) if r.size else math.nan)
        return np.array(res) if per_wavelength else res[0]


def concat(bundles: Sequence[RayBundle], assign_field: bool = True) -> RayBundle:
    """Mehrere Bündel zu einem zusammenfassen; ``field`` nummeriert die Teile."""
    fields = [np.full(len(b), i, dtype=np.int64) if assign_field else b.field
              for i, b in enumerate(bundles)]
    return RayBundle(
        np.concatenate([b.p for b in bundles]),
        np.concatenate([b.d for b in bundles]),
        np.concatenate([b.wavelength for b in bundles]),
        np.concatenate([b.alive for b in bundles]),
        np.concatenate([b.stopped_at for b in bundles]),
        np.concatenate([b.opl for b in bundles]),
        np.concatenate(fields),
    )


# ---------------------------------------------------------------------------
# Pupillenmuster
# ---------------------------------------------------------------------------
def pupil_points(diameter: float, n: int = 6, pattern: str = "hexapolar",
                 seed: int | None = 0):
    """Punkte (x, y) auf einer Kreisfläche mit Durchmesser ``diameter``.

    ``hexapolar``: Mittelpunkt + n Ringe mit 6k Punkten (1 + 3n(n+1) Punkte);
    ``grid``: n×n-Gitter, auf den Kreis beschnitten; ``fan_y``/``fan_x``:
    n Punkte auf einem Durchmesser; ``random``: n Zufallspunkte.
    """
    a = diameter / 2.0
    if pattern == "hexapolar":
        xs, ys = [0.0], [0.0]
        for k in range(1, n + 1):
            rho = a * k / n
            phi = np.arange(6 * k) * (2.0 * np.pi / (6 * k))
            xs.append(rho * np.cos(phi))
            ys.append(rho * np.sin(phi))
        return np.concatenate([np.atleast_1d(v) for v in xs]), np.concatenate(
            [np.atleast_1d(v) for v in ys])
    if pattern == "grid":
        u = np.linspace(-a, a, n)
        x, y = np.meshgrid(u, u)
        x, y = x.ravel(), y.ravel()
        m = x * x + y * y <= a * a * (1 + 1e-12)
        return x[m], y[m]
    if pattern == "fan_y":
        y = np.linspace(-a, a, n)
        return np.zeros(n), y
    if pattern == "fan_x":
        x = np.linspace(-a, a, n)
        return x, np.zeros(n)
    if pattern == "random":
        rng = np.random.default_rng(seed)
        rho = a * np.sqrt(rng.random(n))
        phi = 2 * np.pi * rng.random(n)
        return rho * np.cos(phi), rho * np.sin(phi)
    raise ValueError(f"Unbekanntes Muster {pattern!r}; möglich: {_PATTERNS}")


def _with_wavelengths(p, d, wavelengths, field=0) -> RayBundle:
    """Bündel je Wellenlänge duplizieren."""
    wls = np.atleast_1d(np.asarray(wavelengths, dtype=float))
    k = len(wls)
    n = len(p)
    return RayBundle(np.tile(p, (k, 1)), np.tile(d, (k, 1)),
                     np.repeat(wls, n), field=field)


# ---------------------------------------------------------------------------
# Fabriken (Koordinaten der ersten Fläche bzw. der Objektebene)
# ---------------------------------------------------------------------------
def point_source(origin, target_diameter: float, target_distance: float,
                 n: int = 6, wavelengths=0.5876, pattern: str = "hexapolar",
                 field: int = 0) -> RayBundle:
    """Strahlfächer von einem Punkt ``origin`` auf eine Kreisfläche.

    Die Zielfläche liegt zentriert auf der Achse (x = y = 0) in der Ebene
    z = origin_z + target_distance und hat den Durchmesser ``target_diameter``
    (vgl. CreateFieldFromPoint2Surface.m: Ziel ist die Apertur einer Fläche).
    """
    origin = np.asarray(origin, dtype=float).reshape(3)
    x, y = pupil_points(target_diameter, n, pattern)
    target = np.column_stack([x, y, np.full(len(x), origin[2] + target_distance)])
    d = target - origin
    p = np.repeat(origin[None, :], len(x), axis=0)
    return _with_wavelengths(p, d, wavelengths, field)


def collimated(diameter: float, angle_y: float = 0.0, angle_x: float = 0.0,
               n: int = 6, wavelengths=0.5876, pattern: str = "hexapolar",
               z0: float = 0.0, field: int = 0) -> RayBundle:
    """Parallelstrahlbündel unter den Feldwinkeln angle_x, angle_y (Grad).

    Die Startpunkte liegen in der Ebene z = z0; d ∝ (tan αx, tan αy, 1).
    """
    x, y = pupil_points(diameter, n, pattern)
    p = np.column_stack([x, y, np.full(len(x), z0)])
    d = np.array([math.tan(math.radians(angle_x)),
                  math.tan(math.radians(angle_y)), 1.0])
    d = np.repeat(d[None, :], len(x), axis=0)
    return _with_wavelengths(p, d, wavelengths, field)


def meridional_fan(height_range, angle: float = 0.0, n: int = 11,
                   wavelengths=0.5876, z0: float = 0.0, field: int = 0) -> RayBundle:
    """2D-Fächer: n Strahlen bei x = 0, y in ``height_range``, Winkel zu z (Grad)."""
    y = np.linspace(height_range[0], height_range[1], n)
    p = np.column_stack([np.zeros(n), y, np.full(n, z0)])
    a = math.radians(angle)
    d = np.repeat(np.array([[0.0, math.sin(a), math.cos(a)]]), n, axis=0)
    return _with_wavelengths(p, d, wavelengths, field)


def single_ray(p, d, wavelength=0.5876) -> RayBundle:
    """Ein Strahl (für Tests und paraxiale Vergleiche)."""
    return RayBundle(np.asarray(p, dtype=float).reshape(1, 3),
                     np.asarray(d, dtype=float).reshape(1, 3), wavelength)
