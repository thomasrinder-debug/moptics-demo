"""Parameterkurve (Zemax „Universal Plot 1D“, Handbuch S. 212 f.), ohne Qt.

Eine unabhängige Größe x läuft von ``start`` bis ``stop`` in ``steps``
Werten (Endpunkte eingeschlossen); für jeden Wert wird das System neu
gebaut und ein Operand y ausgewertet. Unabhängige Größe:

- eine Zelle des Lens Data Editors (:class:`CellParameter`: Zeile und
  Spalte, z. B. Tilt X eines Coordinate Break),
- ein Systemwert (:class:`SystemParameter`): Aperturwert, ein Feld oder
  eine Wellenlänge.

Abhängige Größe: ein Strahloperand (:class:`~.operands.RayOperand`) oder
``"EFFL"`` (Brennweite). Punkte ohne Wert (Totalreflexion, vignettiert,
nicht rechenbar) bleiben als Lücke mit Grund stehen.
"""

from __future__ import annotations

import copy
import csv
import io
import math
from dataclasses import dataclass, field

import numpy as np

from .build import build
from .document import ALLOWED_SOLVES, LensDocument, Variable
from .i18n import Msg, render
from .operands import RAY_OPERANDS, RayOperand, RayTracer

SYSTEM_KEYS = ("aperture_value", "field", "wavelength")


@dataclass(frozen=True)
class CellParameter:
    row_id: str
    column: str

    def label(self, doc: LensDocument) -> str:
        return f"{self.column} {doc.label(doc.index_of(self.row_id))}"

    def apply(self, doc: LensDocument, x: float) -> None:
        r = doc.row(self.row_id)
        c = r.cell(self.column)
        c.value = float(x)
        if c.solve is not None and not isinstance(c.solve, Variable):
            c.solve = None
        doc.revision += 1


@dataclass(frozen=True)
class SystemParameter:
    key: str                     # "aperture_value", "field", "wavelength"
    index: int = 0               # Feld- bzw. Wellenlängennummer (ab 0)

    def label(self, doc: LensDocument) -> str:
        if self.key == "aperture_value":
            return doc.system.aperture_type
        return render(Msg(f"universal.label_{self.key}", n=self.index + 1))

    def apply(self, doc: LensDocument, x: float) -> None:
        sd = doc.system
        if self.key == "aperture_value":
            sd.aperture_value = float(x)
        elif self.key == "field":
            lst = list(sd.fields)
            lst[self.index] = (float(x), lst[self.index][1])
            sd.fields = lst
        elif self.key == "wavelength":
            lst = list(sd.wavelengths)
            lst[self.index] = (float(x), lst[self.index][1])
            sd.wavelengths = lst
        else:
            raise ValueError(Msg("universal.unknown_parameter",
                                 name=self.key))
        doc.revision += 1


@dataclass
class SweepResult:
    x: np.ndarray
    y: np.ndarray
    reasons: list                # "" bei gültigem Wert
    x_label: str
    y_label: str
    y_unit: str = ""
    seconds: float = 0.0
    notes: list = field(default_factory=list)

    def table(self) -> list[tuple[float, float, str]]:
        return [(float(a), float(b), r) for a, b, r in
                zip(self.x, self.y, self.reasons)]

    def csv(self) -> str:
        """CSV mit Semikolon und Dezimalpunkt (x; y; Grund)."""
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";", lineterminator="\n")
        w.writerow([self.x_label, f"{self.y_label} {self.y_unit}".strip(),
                    "Grund"])
        for a, b, r in self.table():
            w.writerow([repr(a), "" if math.isnan(b) else repr(b), r])
        return buf.getvalue()


def evaluate(model, operand) -> tuple[float, str]:
    """Wert und Grund (leer) eines Operanden für ein gebautes Modell."""
    if operand == "EFFL":
        c = model.characteristics
        if c is None or c.afocal or not math.isfinite(c.f_prime):
            return math.nan, str(Msg("operands.no_focal"))
        return float(c.f_prime), ""
    v = RayTracer(model).evaluate(operand)
    return v.value, v.reason


def operand_label(operand) -> tuple[str, str]:
    if operand == "EFFL":
        return render(Msg("operands.EFFL")), "mm"
    text, unit = RAY_OPERANDS[operand.name]
    return render(text), unit


def sweep(doc: LensDocument, parameter, start: float, stop: float,
          steps: int, operand, engine: str = "auto") -> SweepResult:
    """Parameterkurve rechnen; ``doc`` bleibt unverändert."""
    import time
    if steps < 2:
        raise ValueError(Msg("universal.steps"))
    t0 = time.perf_counter()
    work = copy.deepcopy(doc)
    xs = np.linspace(float(start), float(stop), int(steps))
    ys = np.full(len(xs), math.nan)
    reasons = []
    for k, x in enumerate(xs):
        try:
            parameter.apply(work, x)
            model = build(work, engine=engine)
            if not model.ok:
                errs = [str(i) for i in model.issues
                        if getattr(i, "level", "") == "Fehler"]
                raise ValueError(Msg("universal.build_failed",
                                     text="; ".join(errs[:1])))
            ys[k], why = evaluate(model, operand)
        except Exception as e:  # noqa: BLE001 - Lücke mit Grund
            why = str(e.args[0] if e.args else e)
        reasons.append(why if math.isnan(ys[k]) else "")
    y_label, unit = operand_label(operand)
    return SweepResult(xs, ys, reasons, parameter.label(doc), y_label, unit,
                       time.perf_counter() - t0)


def cell_columns() -> tuple:
    """Spalten des Lens Data Editors, die als unabhängige Größe taugen."""
    return tuple(c for c in ALLOWED_SOLVES if c not in ("glass",))


__all__ = ["CellParameter", "RayOperand", "SYSTEM_KEYS", "SweepResult",
           "SystemParameter", "cell_columns", "evaluate", "operand_label",
           "sweep"]
