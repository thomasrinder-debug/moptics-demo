"""Optimierung und Quick Focus für den Designer (ohne Qt).

Variablen sind die Zellen mit Lösung V (Taste F8). Der Kern optimiert sein
eigenes System (Levenberg-Marquardt, :func:`moptics.kern.optimize`) bzw.
sucht global (:func:`moptics.kern.global_search`, „Hammer“); das Ergebnis
schreibt :func:`apply` als einen Rückgängig-Schritt in das Dokument.

Einschränkung bis Kern-Wunsch 9: Lösungen M, P, F und E laufen während der
Optimierung nicht mit; sie bleiben auf dem Wert der Startrevision und
werden nach dem Zurückschreiben neu aufgelöst.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .. import kern
from .analyses import _Launcher, kern_k3
from .build import build
from .document import (ABCD_COLUMNS, GRATING_COLUMNS, KIND_COLUMNS,
                       LensDocument, MarginalHeight)
from .i18n import Msg
from .operands import RAY_OPERANDS

# Zielgrößen des Kerns mit Klartext; „surface“: braucht eine Fläche.
# Klartexte als Msg in der Sprache beim Import; die Oberfläche setzt sie
# mit ``i18n.render`` neu.
OPERANDS = {
    "efl": (Msg("optimize.operand.efl"), False),
    "image_distance": (Msg("optimize.operand.image_distance"), False),
    "fno": (Msg("optimize.operand.fno"), False),
    "amag": (Msg("optimize.operand.amag"), False),
    "thickness": (Msg("optimize.operand.thickness"), True),
    # Strahloperanden (Python, optimize_py): Fläche, Strahl Hx Hy Px Py
    **{k: (text, True) for k, (text, _unit) in RAY_OPERANDS.items()},
}
KIND_COLUMNS_ALL = (*GRATING_COLUMNS, *ABCD_COLUMNS)

KIND = {"radius": "curvature", "thickness": "thickness", "conic": "conic",
        "focal_length": "power", "lines_per_um": "grating_t",
        "grating_order": "grating_order"}
KIND_TEXT = {"curvature": Msg("optimize.kind.curvature"),
             "thickness": Msg("optimize.kind.thickness"),
             "conic": Msg("optimize.kind.conic"),
             "power": Msg("optimize.kind.power"),
             "grating_t": Msg("optimize.kind.grating_t"),
             "grating_order": Msg("optimize.kind.grating_order"),
             "value": Msg("operands.kind_value")}


@dataclass
class OptVariable:
    """Variable mit Grenzen in Kern-Einheiten (Krümmung statt Radius,
    Brechkraft statt Brennweite); None = frei."""

    row_id: str
    column: str
    index: int
    kind: str
    start: float
    lower: float | None = None
    upper: float | None = None

    def as_kern(self):
        return (self.kind, self.index, self.lower, self.upper)


@dataclass
class Operand:
    name: str
    target: float
    weight: float = 1.0
    surface: int | None = None
    # nur Strahloperanden: normiertes Feld und Pupille, Wellenlänge
    hx: float = 0.0
    hy: float = 0.0
    px: float = 0.0
    py: float = 0.0
    wave: int | None = None

    def as_kern(self):
        return (self.name, self.target, self.weight, self.surface)


@dataclass
class OptSettings:
    operands: list = field(default_factory=list)
    spot_weight: float = 1.0       # Gewicht des RMS-Spots (0 = ohne)
    rings: int = 3
    reference: str = "centroid"    # oder "chief"
    max_iter: int = 100
    starts: int = 0                # > 0: globale Suche (Hammer)
    seed: int = 0


@dataclass
class OptResult:
    variables: list
    x_start: list
    x: list
    merit_start: float
    merit: float
    iterations: int
    reason: str
    history: list
    notes: list


def _to_kern_value(column: str, value: float) -> float:
    if column in ("radius", "focal_length"):
        return 0.0 if math.isinf(value) else 1.0 / value
    return float(value)


def _from_kern_value(column: str, x: float) -> float:
    if column in ("radius", "focal_length"):
        return math.inf if x == 0.0 else 1.0 / x
    return float(x)


def default_bounds(var: OptVariable) -> tuple[float, float]:
    """Grenzen für die globale Suche, wenn keine gesetzt sind."""
    x = var.start
    if var.kind in ("curvature", "power"):
        m = max(2.0 * abs(x), 1.0 / 20.0)
        return (-m, m)
    if var.kind == "thickness":
        return (0.0, max(3.0 * x, x + 50.0))
    return (-5.0, 5.0)


def variables(doc: LensDocument, model=None) -> list[OptVariable]:
    """Variablen des Dokuments mit Startwerten (aufgelöste Werte)."""
    model = model or build(doc)
    out = []
    for rid, col in doc.variables():
        i = doc.index_of(rid)
        row = doc.rows[i]
        if col == "radius" and row.kind == "PARAXIAL":
            continue
        if col == "focal_length" and row.kind != "PARAXIAL":
            continue
        if col in KIND_COLUMNS_ALL and col not in KIND_COLUMNS.get(
                row.kind, ()):
            continue
        v = model.resolved.values[rid][col]
        # Tilt/Decenter eines CB kann der Kern nicht variieren (Wunsch 14):
        # Art "value", optimiert dann optimize_py
        out.append(OptVariable(rid, col, i, KIND.get(col, "value"),
                               _to_kern_value(col, v)))
    return out


def _solve_notes(doc: LensDocument) -> list[str]:
    n = sum(1 for r in doc.rows for col in ("radius", "thickness", "conic",
                                            "focal_length", "glass")
            if r.cell(col).solve is not None
            and r.cell(col).solve.code in ("M", "P", "F", "E"))
    if not n:
        return []
    return [Msg("optimize.solves_fixed", n=n)]


def _kern_setup(doc: LensDocument):
    if not kern_k3():
        raise RuntimeError(Msg("optimize.needs_kern"))
    from .analyses import kern_k7
    from .solve import resolve
    if not kern_k7() and resolve(doc).tilted:
        raise ValueError(Msg("optimize.tilted_k7"))
    model = build(doc, engine="kern")
    if not model.ok:
        raise ValueError(Msg("optimize.has_errors"))
    la = _Launcher(model, True)
    return model, la.ks, la.st


def run(doc: LensDocument, settings: OptSettings, vars_=None,
        callback=None) -> OptResult:
    """Optimieren (``starts`` = 0) oder global suchen (Hammer).

    ``callback(iteration, merit, x)`` je Iteration (nur lokal); Rückgabe
    False bricht ab. Das Dokument bleibt unverändert.
    """
    model, ks, st = _kern_setup(doc)
    vars_ = variables(doc, model) if vars_ is None else vars_
    if not vars_:
        raise ValueError(Msg("optimize.no_variables"))
    ops = [o.as_kern() for o in settings.operands]
    if settings.spot_weight <= 0 and not ops:
        raise ValueError(Msg("optimize.empty_merit"))
    notes = _solve_notes(doc)
    from . import optimize_py
    if optimize_py.needed(settings, vars_):
        return optimize_py.run(doc, settings, vars_, callback, notes)
    if settings.starts > 0:
        kv = []
        for v in vars_:
            lo, hi = v.lower, v.upper
            if lo is None or hi is None:
                dlo, dhi = default_bounds(v)
                lo = dlo if lo is None else lo
                hi = dhi if hi is None else hi
            kv.append((v.kind, v.index, lo, hi))
        res = kern.global_search(
            ks, st, kv, ops, starts=settings.starts, seed=settings.seed,
            rings=settings.rings, reference=settings.reference,
            spot_weight=settings.spot_weight, max_iter=settings.max_iter)
        best = res[0]
        start = next((r for r in res if r.get("start") == 0), best)
        notes.append(Msg("optimize.global_note", runs=len(res),
                         start=best.get("start")))
        return OptResult(vars_, [v.start for v in vars_], list(best["x"]),
                         float(start["merit_start"]), float(best["merit"]),
                         int(best["iterations"]), str(best["reason"]),
                         list(best["history"]), notes)
    res = kern.optimize(ks, st, [v.as_kern() for v in vars_], ops,
                        rings=settings.rings, reference=settings.reference,
                        spot_weight=settings.spot_weight,
                        max_iter=settings.max_iter, callback=callback)
    return OptResult(vars_, list(res["x_start"]), list(res["x"]),
                     float(res["merit_start"]), float(res["merit"]),
                     int(res["iterations"]), str(res["reason"]),
                     list(res["history"]), notes)


def merit_value(doc: LensDocument, settings: OptSettings) -> float:
    """Wert der Zielfunktion für den aktuellen Stand."""
    model, ks, st = _kern_setup(doc)
    from . import optimize_py
    vars_ = variables(doc, model)
    if optimize_py.needed(settings, vars_):
        r = optimize_py.residuals_for(doc, settings)(
            vars_, [x.start for x in vars_])
        return float(math.sqrt(float((r * r).sum())))
    v, _ = kern.merit(ks, st, [o.as_kern() for o in settings.operands],
                      rings=settings.rings, reference=settings.reference,
                      spot_weight=settings.spot_weight)
    return float(v)


def apply(doc: LensDocument, result: OptResult,
          label: str | None = None) -> None:
    """Ergebnis als einen Rückgängig-Schritt ins Dokument schreiben
    (``label`` None: „Optimierung“)."""
    with doc.group(label or Msg("optimize.undo.optimize")):
        for v, x in zip(result.variables, result.x):
            doc.set_value(v.row_id, v.column, _from_kern_value(v.column, x))


def quick_focus(doc: LensDocument, rings: int = 4,
                reference: str = "centroid") -> dict:
    """Bildabstand (Dicke vor IMA) auf kleinsten RMS-Spot über alle Felder
    und Wellenlängen stellen (Zemax „Quick Focus“). Eine Lösung M auf
    dieser Dicke wird dabei aufgehoben. Rückgabe: Kern-Ergebnis."""
    model, ks, st = _kern_setup(doc)
    res = dict(kern.quick_focus(ks, st, None, rings, reference))
    i = int(res["surface"])
    row = doc.rows[i]
    with doc.group(Msg("optimize.undo.quick_focus")):
        if isinstance(row.thickness.solve, MarginalHeight):
            doc.set_solve(row.id, "thickness", None)
        doc.set_value(row.id, "thickness", float(res["thickness"]))
    res.pop("system", None)
    return res


__all__ = [
    "KIND_TEXT", "OPERANDS", "OptResult", "OptSettings", "OptVariable",
    "Operand", "apply", "default_bounds", "merit_value", "quick_focus",
    "run", "variables",
]
