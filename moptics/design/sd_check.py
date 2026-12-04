"""Strahlen außerhalb des Halbdurchmessers (Hinweis statt Abschneiden).

Seit 3. Dezember 2026 beschneidet der Halbdurchmesser einer Fläche keine
Strahlen mehr (wie Zemax, Handbuch „Semi-Diameter“ und „Surface
Aperture“): Er bestimmt nur Zeichnung, Randdicke und Linsenkörper.
Strahlen schneidet nur eine ausdrücklich gesetzte Flächenapertur ab.

Ist ein Halbdurchmesser fest vorgegeben (U) und laufen Strahlen außerhalb
davon durch die Fläche, meldet :func:`check` je Fläche eine Warnung mit
dem Feld, in dem es am weitesten hinausgeht, und wie weit. Die Warnung
trägt ``row_id`` und ``column="semi_diameter"``, damit der Assistent sie
der Zelle zuordnen kann („beheben“: Halbdurchmesser vergrößern oder eine
Flächenapertur setzen; „erklären“).

Geprüft werden die Randstrahlen (Pupillenrand, ``n_rim`` Richtungen) und
der Hauptstrahl jedes Feldes bei der Hauptwellenlänge. Nicht geprüft:
Flächen mit eigener Flächenapertur (dort wird ohnehin abgeschnitten), die
Blende bei Aperturtyp FLOAT (ihr Halbdurchmesser legt das Bündel fest),
Coordinate Breaks.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import geometry
from .i18n import Msg
from .solve import Issue

TOL = 1e-6                     # mm, Rundung


@dataclass(frozen=True)
class Outside:
    """Strahlen außerhalb des Halbdurchmessers einer Fläche."""

    row_id: str
    surface: int               # Index der Fläche
    field: int                 # Feldnummer ab 0 (am weitesten außerhalb)
    semi_diameter: float       # mm
    height: float              # größte Strahlhöhe in mm
    excess: float              # height − semi_diameter in mm


def _skip(model, i: int, row) -> bool:
    if row.semi_diameter is None or row.kind == "COORDBRK":
        return True
    if getattr(row, "aperture", None) is not None:
        return True
    return (model.doc_system.aperture_type == "FLOAT"
            and i == model.stop)


def find(model, launcher, n_rim: int = 32) -> list[Outside]:
    """Flächen, an denen Strahlen außerhalb des festen Halbdurchmessers
    liegen (je Fläche das ungünstigste Feld)."""
    rows = model.doc_rows
    todo = [i for i, r in enumerate(rows) if not _skip(model, i, r)]
    if not todo:
        return []
    phi = np.linspace(0.0, 2.0 * np.pi, n_rim, endpoint=False)
    px = np.concatenate([[0.0], np.cos(phi)])
    py = np.concatenate([[0.0], np.sin(phi)])
    fr = geometry.frames(rows, model.resolved,
                         model.doc_system.object_reference, reference=0)
    worst: dict[int, Outside] = {}
    for k in range(len(launcher.fields)):
        p, d, ok = launcher.rays(k, px, py, model.primary)
        res = launcher.trace(p, d, model.primary, history=True)
        h = np.asarray(res.history)               # (n_surf, N, 3)
        stopped = np.asarray(res.stopped_at)
        alive = np.asarray(res.alive)
        for i in todo:
            reached = ok & (alive | (stopped > i))
            if not reached.any():
                continue
            loc = (h[i][reached] - fr[i].o) @ fr[i].R
            loc = loc[np.all(np.isfinite(loc), axis=1)]
            if not len(loc):
                continue
            ap = rows[i].semi_diameter
            r = float(np.hypot(loc[:, 0], loc[:, 1]).max())
            if r > ap + TOL and (i not in worst or r > worst[i].height):
                worst[i] = Outside(rows[i].id, i, k, float(ap), r, r - ap)
    return [worst[i] for i in sorted(worst)]


def issues(model, launcher, labels=None) -> list[Issue]:
    """Warnungen für :attr:`AnalysisResult.issues`."""
    out = []
    for o in find(model, launcher):
        row = (model.labels[o.surface] if labels is None
               else labels[o.surface])
        out.append(Issue("Warnung", Msg(
            "sd_check.outside", row=row, field=o.field + 1,
            excess=round(o.excess, 4), sd=round(o.semi_diameter, 4),
            height=round(o.height, 4)), o.row_id, "semi_diameter"))
    return out


__all__ = ["Outside", "find", "issues"]
