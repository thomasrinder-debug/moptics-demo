"""Werkzeuge für Spiegel und Koordinatentransformationen (ohne Qt).

Nach Zemax „Tools“ (Handbuch S. 254–262). Jedes Werkzeug ist ein
Rückgängig-Schritt (:meth:`LensDocument.group`).

- :func:`add_fold_mirror`: eine plane Hilfsfläche in Luft wird Faltspiegel
  zwischen zwei Coordinate Breaks; alle folgenden Radien und Dicken wechseln
  das Vorzeichen.
- :func:`tilt_decenter_elements`: eine Gruppe von Flächen verkippen bzw.
  dezentrieren und dahinter in das alte Koordinatensystem zurückkehren.
- :func:`reverse_elements`: Reihenfolge einer Gruppe umkehren.
"""

from __future__ import annotations

import math

from .document import (
    CB_COLUMNS, MIRROR, Cell, LensDocument, Pickup, Variable,
)
from .i18n import Msg


def _flip_cell(cell: Cell, column: str, first_flipped: int, doc) -> None:
    """Vorzeichen eines Radius bzw. einer Dicke umkehren; Pickups von einer
    Fläche vor dem Wechsel bekommen den umgekehrten Faktor."""
    v = cell.value
    if isinstance(v, float) and not math.isinf(v):
        cell.value = -v
    elif isinstance(v, float):
        cell.value = v                      # ∞ bleibt ∞ (eben)
    s = cell.solve
    if isinstance(s, Pickup):
        try:
            src = doc.index_of(s.source)
        except KeyError:
            return
        if src < first_flipped:
            cell.solve = Pickup(s.source, -s.scale, -s.offset)


def add_fold_mirror(doc: LensDocument, row, reflect_angle: float = 90.0,
                    axis: str = "X") -> tuple[str, str]:
    """Faltspiegel einfügen (Zemax „Add Fold Mirror“, S. 255).

    ``row``: plane Standardfläche in Luft an der Faltstelle (Hilfsfläche).
    ``reflect_angle``: Winkel zwischen einfallendem und reflektiertem
    Strahl in Grad; ``axis``: Kippung um die lokale x- oder y-Achse. Vor und
    hinter der Fläche kommt je ein Coordinate Break mit Tilt = Winkel/2 (der
    zweite als Pickup des ersten); die Dicke der Fläche wandert negativ in
    den zweiten CB. Alle folgenden Radien und Dicken wechseln das Vorzeichen.
    Liefert die IDs der beiden CBs.
    """
    r = doc.row(row)
    i = doc.index_of(r.id)
    if not 0 < i < len(doc.rows) - 1:
        raise ValueError(Msg("lens_tools.fold_range"))
    if r.kind != "STANDARD" or not math.isinf(float(r.radius.value)) \
            or r.glass.value or r.tilt is not None:
        raise ValueError(Msg("lens_tools.fold_needs_dummy"))
    if r.is_stop:
        raise ValueError(Msg("lens_tools.fold_stop"))
    axis = axis.upper()
    if axis not in ("X", "Y"):
        raise ValueError(Msg("lens_tools.fold_axis"))
    col = "tilt_x" if axis == "X" else "tilt_y"
    half = 0.5 * float(reflect_angle)
    t = float(r.thickness.value)
    with doc.group(Msg("lens_tools.undo.fold")):
        cb1 = doc.insert_row(i, kind="COORDBRK", comment="Faltung vor",
                             **{col: half})
        k = doc.index_of(r.id)
        cb2 = doc.insert_row(k + 1, kind="COORDBRK", comment="Faltung nach",
                             thickness=-t)
        doc.set_solve(cb2, col, Pickup(cb1, 1.0, 0.0))
        doc.set_value(r.id, "glass", MIRROR)
        doc.set_value(r.id, "thickness", 0.0)
        if r.thickness.solve is not None:
            doc.set_solve(r.id, "thickness", None)
        first = doc.index_of(cb2) + 1

        def flip():
            for j in range(first, len(doc.rows)):
                x = doc.rows[j]
                _flip_cell(x.radius, "radius", first, doc)
                if j < len(doc.rows) - 1:
                    _flip_cell(x.thickness, "thickness", first, doc)
        doc._change(Msg("lens_tools.undo.flip_following"), flip)
    return cb1, cb2


def tilt_decenter_elements(doc: LensDocument, first, last,
                           decenter_x: float = 0.0, decenter_y: float = 0.0,
                           tilt_x: float = 0.0, tilt_y: float = 0.0,
                           tilt_z: float = 0.0,
                           order: int = 0) -> tuple[str, str, str]:
    """Flächen ``first`` … ``last`` verkippen/dezentrieren (Zemax
    „Tilt/Decenter Elements“, S. 254).

    Vor ``first`` ein CB mit den Werten; hinter ``last`` eine Hilfsfläche,
    die entlang der verkippten Achse zum Scheitel des ersten CB
    zurückläuft, und ein CB mit Pickups (Faktor −1, umgekehrte Reihenfolge),
    der das alte Koordinatensystem herstellt. Dessen Dicke ist der alte
    Abstand bis zur nächsten Fläche, gezählt ab dem ersten CB. Lösungen auf
    den Dicken der Gruppe (außer Variablen) werden durch ihre aufgelösten
    Werte ersetzt, sonst liefe der Rückweg mit veralteten Zahlen.
    Liefert die IDs (CB vor, Hilfsfläche, CB nach).
    """
    a = doc.index_of(doc.row(first).id)
    b = doc.index_of(doc.row(last).id)
    if not 0 < a <= b < len(doc.rows) - 1:
        raise ValueError(Msg("lens_tools.group_range"))
    if not any((decenter_x, decenter_y, tilt_x, tilt_y, tilt_z)):
        raise ValueError(Msg("lens_tools.all_zero"))
    from .solve import resolve
    res = resolve(doc)
    group = [doc.rows[j] for j in range(a, b + 1)]
    thick = {r.id: (res.values[r.id]["thickness"] if res.ok
                    else float(r.thickness.value)) for r in group}
    if any(math.isinf(t) for t in thick.values()):
        raise ValueError(Msg("lens_tools.group_infinite"))
    span = sum(thick.values())
    last_id = doc.rows[b].id
    vals = dict(zip(CB_COLUMNS, (decenter_x, decenter_y, tilt_x, tilt_y,
                                 tilt_z)))
    with doc.group(Msg("lens_tools.undo.tilt_decenter")):
        for r in group:
            sv = r.thickness.solve
            if sv is not None and not isinstance(sv, Variable):
                doc.set_solve(r.id, "thickness", None)
                doc.set_value(r.id, "thickness", thick[r.id])
        cb1 = doc.insert_row(a, kind="COORDBRK", comment="Gruppe kippen",
                             order=int(order), **vals)
        k = doc.index_of(last_id)
        g = doc.rows[k].glass.value
        dummy = doc.insert_row(k + 1, comment="Rückweg", thickness=-span,
                               glass="" if g == MIRROR else g)
        cb2 = doc.insert_row(k + 2, kind="COORDBRK", comment="Zurück",
                             order=0 if order else 1, thickness=span)
        for c in CB_COLUMNS:
            if vals[c]:
                doc.set_solve(cb2, c, Pickup(cb1, -1.0, 0.0))
    return cb1, dummy, cb2


def reverse_elements(doc: LensDocument, first, last) -> None:
    """Reihenfolge der Flächen ``first`` … ``last`` umkehren (Zemax
    „Reverse Elements“, S. 262).

    Radien wechseln das Vorzeichen, Gläser und Dicken wandern mit den
    Zwischenräumen; die Abstände zur Umgebung bleiben. Spiegel bleiben
    Spiegel, das Medium hinter ihnen folgt dem Medium davor. Lösungen auf
    den umgekehrten Daten werden entfernt (Variablen bleiben). Gruppen mit
    Coordinate Break oder Tilt/Decenter lehnt das Werkzeug ab.
    """
    a = doc.index_of(doc.row(first).id)
    b = doc.index_of(doc.row(last).id)
    if not 0 < a < b < len(doc.rows) - 1:
        raise ValueError(Msg("lens_tools.reverse_range"))
    grp = doc.rows[a:b + 1]
    if any(r.kind == "COORDBRK" or r.tilt is not None for r in grp):
        raise ValueError(Msg("lens_tools.reverse_unsupported"))

    def medium_before(j: int) -> str:
        """Glas des Raums vor Zeile j (Spiegel übernehmen das Medium)."""
        k = j - 1
        while k > 0 and doc.rows[k].is_mirror:
            k -= 1
        g = doc.rows[k].glass.value if k > 0 else ""
        return "" if str(g).upper() == MIRROR else g

    media = [medium_before(j) for j in range(a, b + 1)]   # vor jeder Fläche
    gaps = [float(doc.rows[j].thickness.value) for j in range(a, b + 1)]

    def keep(cell: Cell) -> Cell:
        s = cell.solve if isinstance(cell.solve, Variable) else None
        return Cell(cell.value, s)

    def fn():
        old = [doc.rows[j] for j in range(a, b + 1)]
        new = list(reversed(old))
        n = len(old)
        for m, r in enumerate(new):
            j_old = n - 1 - m                   # Index in old
            rad = float(r.radius.value)
            r.radius = keep(Cell(-rad if not math.isinf(rad) else rad,
                                 r.radius.solve))
            r.conic = keep(r.conic)
            r.focal_length = keep(r.focal_length)
            if not r.is_mirror:
                r.glass = Cell(media[j_old])
            # Dicke hinter der neuen Fläche: Raum vor der alten Fläche
            r.thickness = keep(Cell(gaps[j_old - 1] if j_old > 0
                                    else gaps[-1], r.thickness.solve))
        doc.rows[a:b + 1] = new
    doc._change(Msg("lens_tools.undo.reverse"), fn)


__all__ = ["add_fold_mirror", "reverse_elements", "tilt_decenter_elements"]
