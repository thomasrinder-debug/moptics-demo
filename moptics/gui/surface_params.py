"""Par-Spalten des Lens Data Editors je Flächenart (wie Zemax).

Zemax zeigt die Parameter einer Fläche in den Spalten „Par 1 … Par 8“;
was sie bedeuten, hängt von der Flächenart ab. Im Designer tragen die
Spalten 1–6 die Namen des Coordinate Break (Dez. X … Order), dazu kommen
Par 7 und Par 8. Für Gitter und ABCD-Fläche bildet :func:`param_key` die
Spalte auf die Zelle des Dokuments ab; :func:`header` liefert den
Spaltenkopf für die gewählte Zeile, :func:`tip` den Tooltip.

Gitter (Zemax „Diffraction Grating“): Par 1 = Linien pro µm T, Par 2 =
Beugungsordnung M. ABCD (Zemax „ABCD“): Par 1 … 8 = Ax, Bx, Cx, Dx, Ay,
By, Cy, Dy.
"""

from __future__ import annotations

from PySide6.QtCore import QT_TRANSLATE_NOOP

from ..design.document import ABCD_COLUMNS, GRATING_COLUMNS
from .i18n import tr

# Spalten des Editors in Zemax-Reihenfolge Par 1 … Par 8
PAR_COLUMNS = ("decenter_x", "decenter_y", "tilt_x", "tilt_y", "tilt_z",
               "order", "par7", "par8")

PARAM_MAP = {
    "GRATING": dict(zip(PAR_COLUMNS, GRATING_COLUMNS)),
    "ABCD": dict(zip(PAR_COLUMNS, ABCD_COLUMNS)),
}

HEADER = {
    "lines_per_um": QT_TRANSLATE_NOOP("", "T (Linien/µm)"),
    "grating_order": QT_TRANSLATE_NOOP("", "Ordnung M"),
    **{c: c[-2:].capitalize() for c in ABCD_COLUMNS},   # Ax, Bx, …
}

TIP = {
    "lines_per_um": QT_TRANSLATE_NOOP(
        "", "Gitter: Linien pro µm T = 1/g (g Gitterkonstante in µm); "
        "Striche parallel zur lokalen x-Achse (Zemax Par 1)"),
    "grating_order": QT_TRANSLATE_NOOP(
        "", "Gitter: Beugungsordnung M; M > 0 lenkt nach +y. Gittergleichung "
        "n′ sin θ′ = n sin θ + M λ T (Zemax Par 2)"),
    "abcd_ax": QT_TRANSLATE_NOOP("", "ABCD: A in x, x′ = A x + B ω "
                                 "(Zemax Par 1)"),
    "abcd_bx": QT_TRANSLATE_NOOP("", "ABCD: B in x / mm (Zemax Par 2)"),
    "abcd_cx": QT_TRANSLATE_NOOP("", "ABCD: C in x / (1/mm), ω′ = C x + D ω; "
                                 "dünne Linse C = −1/f′ (Zemax Par 3)"),
    "abcd_dx": QT_TRANSLATE_NOOP("", "ABCD: D in x (Zemax Par 4)"),
    "abcd_ay": QT_TRANSLATE_NOOP("", "ABCD: A in y (Zemax Par 5)"),
    "abcd_by": QT_TRANSLATE_NOOP("", "ABCD: B in y / mm (Zemax Par 6)"),
    "abcd_cy": QT_TRANSLATE_NOOP("", "ABCD: C in y / (1/mm); dünne Linse "
                                 "C = −1/f′ (Zemax Par 7)"),
    "abcd_dy": QT_TRANSLATE_NOOP("", "ABCD: D in y (Zemax Par 8)"),
    "par7": QT_TRANSLATE_NOOP("", "Par 7: nur ABCD-Fläche (Cy)"),
    "par8": QT_TRANSLATE_NOOP("", "Par 8: nur ABCD-Fläche (Dy)"),
}

KIND_TEXT = {"GRATING": "Diffraction Grating", "ABCD": "ABCD"}


def param_key(kind: str, key: str) -> str:
    """Zelle des Dokuments für Spalte ``key`` in einer Zeile der Art
    ``kind``."""
    return PARAM_MAP.get(kind, {}).get(key, key)


def header(kind: str | None, key: str) -> str | None:
    """Spaltenkopf für die gewählte Zeile (None: Standardkopf)."""
    k = param_key(kind or "", key)
    if k == key:
        return None
    text = HEADER[k]
    return tr(text) if k in GRATING_COLUMNS else text


def tip(key: str) -> str | None:
    t = TIP.get(key)
    return None if t is None else tr(t)


def inactive(row, key: str, i: int, last: int) -> bool | None:
    """Gilt die Zelle in dieser Zeile nicht? None: Regel des Editors."""
    if key in ("par7", "par8"):
        return True
    if key in GRATING_COLUMNS:
        return row.kind != "GRATING"
    if key in ABCD_COLUMNS:
        return row.kind != "ABCD"
    if row.kind == "ABCD" and key in ("radius", "conic"):
        return True
    return None


__all__ = ["HEADER", "KIND_TEXT", "PAR_COLUMNS", "PARAM_MAP", "TIP",
           "header", "inactive", "param_key", "tip"]
