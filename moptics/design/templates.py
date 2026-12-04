"""Vorlagen für Datei → Neu."""

from __future__ import annotations

import math

from .document import (
    WL_C, WL_D, WL_F, Cell, LensDocument, MarginalHeight, SurfaceRow,
    SystemData,
)

WAVELENGTHS_FDC = [(WL_F, 1.0), (WL_D, 1.0), (WL_C, 1.0)]


def empty() -> LensDocument:
    """Leeres System wie in Zemax: OBJ, STO, IMA."""
    return LensDocument("Neues System")


def lens_and_image() -> LensDocument:
    """Vorlage „Linse + Bild“ für den Einstieg.

    Objekt im Unendlichen, bikonvexe Linse aus N-BK7 (Fläche 1 ist die
    Blende), Bildebene im paraxialen Fokus (Lösung M), Eintrittspupille
    10 mm, ein Feld 0°, Wellenlänge d.
    """
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="Linse vorn", radius=Cell(100.0),
                   thickness=Cell(5.0), glass=Cell("N-BK7"), is_stop=True),
        SurfaceRow("s2", comment="Linse hinten", radius=Cell(-100.0),
                   thickness=Cell(95.0, MarginalHeight(0.0))),
        SurfaceRow("s3", comment="Bild"),
    ]
    return LensDocument("Linse + Bild", SystemData(), rows)
