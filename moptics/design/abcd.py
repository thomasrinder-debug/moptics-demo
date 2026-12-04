"""ABCD-Matrix: Zemax-Schreibweise und Vorlesungskonvention (DIN 1335).

Zemax und der Kern (K9a) rechnen je Richtung mit (x, ω): x Höhe, ω
Steigung gegen die Laufrichtung; ``x′ = A x + B ω``, ``ω′ = C x + D ω``.
Die Vorlesung (DIN 1335, Formelsammlung) nimmt (h, σ) mit σ = −u. Dieselbe
Fläche hat dort die Matrix ``[[A, −B], [−C, D]]``: A und D bleiben, B und
C wechseln das Vorzeichen. Eine dünne Linse ist in beiden
``(1, 0, ∓1/f′, 1)`` (Zemax C = −1/f′, DIN C = +1/f′).

Die Brechzahl steht nicht in der Matrix; bei einem Medienwechsel gehört
det = n₁/n₂ (Steigungsschreibweise) in D, wie in Zemax.
"""

from __future__ import annotations

CONVENTIONS = ("ZEMAX", "DIN")


def to_din(m) -> tuple[float, float, float, float]:
    """(A, B, C, D) von Zemax (x, ω) nach DIN 1335 (h, σ)."""
    a, b, c, d = (float(v) for v in m)
    return (a, -b, -c, d)


def from_din(m) -> tuple[float, float, float, float]:
    """(A, B, C, D) von DIN 1335 (h, σ) nach Zemax (x, ω)."""
    return to_din(m)                     # die Umrechnung ist ihr eigenes Inverses


def convert(m, frm: str, to: str):
    """Matrix zwischen ``"ZEMAX"`` und ``"DIN"`` umrechnen."""
    if frm not in CONVENTIONS or to not in CONVENTIONS:
        raise ValueError(f"{frm} → {to}")
    return tuple(float(v) for v in m) if frm == to else to_din(m)


def thin_lens(f: float, convention: str = "ZEMAX"):
    """Dünne Linse mit Brennweite f′ (mm)."""
    m = (1.0, 0.0, -1.0 / f, 1.0)
    return convert(m, "ZEMAX", convention)


def focal_length(m, convention: str = "ZEMAX") -> float:
    """Brennweite f′ = −1/C (Zemax) bzw. 1/C (DIN); inf bei C = 0."""
    c = convert(m, convention, "ZEMAX")[2]
    return float("inf") if c == 0.0 else -1.0 / c


def determinant(m) -> float:
    a, b, c, d = (float(v) for v in m)
    return a * d - b * c


__all__ = ["CONVENTIONS", "convert", "determinant", "focal_length",
           "set_surface_params",
           "from_din", "thin_lens", "to_din"]


def set_surface_params(doc, row_id: str, values: dict) -> bool:
    """Gitter- bzw. ABCD-Parameter einer Zeile als einen Rückgängig-Schritt
    setzen (nur geänderte Werte); True, wenn sich etwas geändert hat."""
    from .i18n import Msg
    row = doc.row(row_id)
    changed = {k: float(v) for k, v in values.items()
               if float(row.cell(k).value) != float(v)}
    if not changed:
        return False
    with doc.group(Msg("k9a.undo_params", row=doc.label(row_id))):
        for k, v in changed.items():
            doc.set_value(row_id, k, v)
    return True
