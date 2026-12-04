"""Flächenapertur einer Zeile (Zemax Surface Properties → Aperture).

Die Flächenapertur beschneidet Strahlen; der Halbdurchmesser legt (nach
Paket H, GUI_KONZEPT B.15.8) künftig nur Zeichnung und Prüfungen fest.
Formen wie Zemax:

- ``CIRCULAR``: Kreis bzw. Ring mit ``r_min`` … ``r_max``
  (Circular Aperture, Min/Max Radius; ``r_min > 0`` ergibt einen Ring),
- ``RECT``: Rechteck mit Halbbreite ``x_half`` und Halbhöhe ``y_half``
  (Rectangular Aperture, X/Y-Half Width),
- ``ELLIPSE``: Ellipse mit Halbachsen ``x_half``, ``y_half``
  (Elliptical Aperture),

jeweils mit Dezentrierung ``decenter_x``, ``decenter_y`` der Apertur
(Aperture X/Y-Decenter) im lokalen System der Fläche.

Für die Zeichnung liefert :meth:`SurfaceAperture.outline` die Randkurve
über einem Parameter u ∈ [0, 1): u = 0 bei +x, 1/4 bei +y, 1/2 bei −x,
3/4 bei −y, beim Rechteck die Ecken genau bei u = 1/8, 3/8, 5/8, 7/8. So
lassen sich die Ränder zweier Flächen Punkt für Punkt verbinden
(Linsenrand, Prismenkörper).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from .i18n import Msg

KINDS = ("CIRCULAR", "RECT", "ELLIPSE")


@dataclass(frozen=True)
class SurfaceAperture:
    kind: str = "CIRCULAR"
    r_min: float = 0.0
    r_max: float = 10.0
    x_half: float = 10.0
    y_half: float = 10.0
    decenter_x: float = 0.0
    decenter_y: float = 0.0

    def validate(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(Msg("aperture.kind_unknown",
                                 value=repr(self.kind),
                                 allowed=", ".join(KINDS)))
        if self.kind == "CIRCULAR":
            if not (self.r_max > 0 and 0 <= self.r_min < self.r_max):
                raise ValueError(Msg("aperture.radii"))
        elif not (self.x_half > 0 and self.y_half > 0):
            raise ValueError(Msg("aperture.half_widths"))
        for v in (self.decenter_x, self.decenter_y):
            if not math.isfinite(v):
                raise ValueError(Msg("aperture.decenter"))

    # --- Lage und Größe ----------------------------------------------------
    @property
    def center(self) -> tuple[float, float]:
        return (float(self.decenter_x), float(self.decenter_y))

    @property
    def decentered(self) -> bool:
        return self.decenter_x != 0.0 or self.decenter_y != 0.0

    @property
    def is_ring(self) -> bool:
        return self.kind == "CIRCULAR" and self.r_min > 0.0

    def half_widths(self) -> tuple[float, float]:
        """Halbe Ausdehnung in x und y (ohne Dezentrierung)."""
        if self.kind == "CIRCULAR":
            return self.r_max, self.r_max
        return self.x_half, self.y_half

    def extent_x(self) -> tuple[float, float]:
        hx, _ = self.half_widths()
        return self.decenter_x - hx, self.decenter_x + hx

    def extent_y(self) -> tuple[float, float]:
        _, hy = self.half_widths()
        return self.decenter_y - hy, self.decenter_y + hy

    def outer_radius(self) -> float:
        """Größter Abstand eines Aperturpunkts vom Scheitel."""
        hx, hy = self.half_widths()
        if self.kind == "CIRCULAR":
            return math.hypot(self.decenter_x, self.decenter_y) + hx
        if self.kind == "ELLIPSE":
            return math.hypot(self.decenter_x, self.decenter_y) + max(hx, hy)
        return math.hypot(abs(self.decenter_x) + hx,
                          abs(self.decenter_y) + hy)

    # --- Rand und Fläche ----------------------------------------------------
    def outline(self, u, inner: bool = False) -> np.ndarray:
        """Randpunkte (n, 2) lokal (mit Dezentrierung) für u ∈ [0, 1);
        ``inner``: Innenrand des Rings."""
        u = np.mod(np.asarray(u, dtype=float), 1.0)
        hx, hy = self.half_widths()
        if self.kind == "RECT":
            keys = np.array([[hx, 0], [hx, hy], [0, hy], [-hx, hy],
                             [-hx, 0], [-hx, -hy], [0, -hy], [hx, -hy],
                             [hx, 0]], dtype=float)
            s = u * 8.0
            k = np.minimum(np.floor(s).astype(int), 7)
            f = (s - k)[:, None]
            xy = keys[k] * (1 - f) + keys[k + 1] * f
        else:
            phi = 2 * np.pi * u
            if inner:
                hx = hy = self.r_min
            xy = np.column_stack([hx * np.cos(phi), hy * np.sin(phi)])
        return xy + np.array(self.center)

    def contains(self, x, y) -> np.ndarray:
        x = np.asarray(x, dtype=float) - self.decenter_x
        y = np.asarray(y, dtype=float) - self.decenter_y
        if self.kind == "RECT":
            return (np.abs(x) <= self.x_half) & (np.abs(y) <= self.y_half)
        if self.kind == "ELLIPSE":
            return (x / self.x_half) ** 2 + (y / self.y_half) ** 2 <= 1.0
        r = np.hypot(x, y)
        return (r <= self.r_max) & (r >= self.r_min)

    # --- Rechnen --------------------------------------------------------------
    def optics_aperture(self):
        """Apertur für die Durchrechnung (``moptics.surfaces``) und eine
        Warnung (oder None), wenn sie nur angenähert wird.

        Kern und numpy kennen Kreis, Ring und Rechteck um den Scheitel.
        Ellipse und Dezentrierung werden durch das umschließende Rechteck
        bzw. den umschließenden Kreis ersetzt (beschneidet eher zu wenig)."""
        from ..surfaces import (
            AnnularAperture, CircularAperture, RectangularAperture,
        )
        note = None
        dx, dy = abs(self.decenter_x), abs(self.decenter_y)
        hx, hy = self.half_widths()
        if self.kind == "RECT" or self.kind == "ELLIPSE":
            if self.kind == "ELLIPSE" or self.decentered:
                note = "approx"
            return RectangularAperture(2 * (dx + hx), 2 * (dy + hy)), note
        if self.decentered:
            return CircularAperture(2 * self.outer_radius()), "approx"
        if self.r_min > 0:
            return AnnularAperture(2 * self.r_max, 2 * self.r_min), None
        return CircularAperture(2 * self.r_max), None

    # --- Datei ----------------------------------------------------------------
    def to_dict(self) -> dict:
        """Nur die Werte, die zur Form gehören (kurze Datei)."""
        d = asdict(self)
        keep = ["kind"] + (["r_min", "r_max"] if self.kind == "CIRCULAR"
                           else ["x_half", "y_half"])
        if self.decentered:
            keep += ["decenter_x", "decenter_y"]
        return {k: d[k] for k in keep}

    @classmethod
    def from_dict(cls, d) -> "SurfaceAperture | None":
        if not d:
            return None
        names = cls.__dataclass_fields__
        ap = cls(**{k: (v if k == "kind" else float(v))
                    for k, v in d.items() if k in names})
        ap.validate()
        return ap


def rect(x_half: float, y_half: float, decenter_x: float = 0.0,
         decenter_y: float = 0.0) -> SurfaceAperture:
    return SurfaceAperture("RECT", x_half=x_half, y_half=y_half,
                           decenter_x=decenter_x, decenter_y=decenter_y)


def circle(r_max: float, r_min: float = 0.0, decenter_x: float = 0.0,
           decenter_y: float = 0.0) -> SurfaceAperture:
    return SurfaceAperture("CIRCULAR", r_min=r_min, r_max=r_max,
                           decenter_x=decenter_x, decenter_y=decenter_y)


__all__ = ["KINDS", "SurfaceAperture", "circle", "rect"]
