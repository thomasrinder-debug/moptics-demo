"""Verlorene Strahlen mit Grund (Gitter, K9a).

Ein Gitter findet für einen Strahl keine ausbreitungsfähige Ordnung, wenn
|n₁ sin θ₁ + M λ T| > n₂ (Kern: Status ``GRATING_ORDER``, Zemax „Ray
missed surface“). Spot und Layout zeigen solche Strahlen nicht; damit
der Grund nicht verloren geht, zählt :func:`grating_losses` sie je Feld
und Wellenlänge im Spotmuster (hexapolar) und :func:`issues` macht daraus
Hinweise mit Fläche, Feld und Wellenlänge. Die Parameterkurve nennt den
Grund je Punkt selbst (:mod:`.operands`).

Andere Verluste (Vignettierung, Totalreflexion) meldet dieses Modul nicht;
sie sind bei vielen Systemen gewollt und würden die Hinweise füllen.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .. import kern
from .i18n import Msg
from .solve import Issue


@dataclass(frozen=True)
class Loss:
    surface: int          # Gitterfläche (Index)
    row_id: str
    field: int            # ab 0
    wave: int             # ab 0
    n_lost: int
    n_total: int


def _pupil(rings: int):
    from .analyses import _hexapolar, capped_rings
    return _hexapolar(capped_rings(rings))     # Demo: Grenze des Kerns


def grating_losses(model, launcher, rings: int = 6) -> list[Loss]:
    rows = model.doc_rows
    if not any(r.kind == "GRATING" for r in rows):
        return []
    px, py = _pupil(rings)
    out = []
    for k in range(len(launcher.fields)):
        for w in range(len(model.wavelengths)):
            p, d, ok = launcher.rays(k, px, py, w)
            res = launcher.trace(p, d, w)
            st = np.asarray(res.status)
            at = np.asarray(res.stopped_at)
            lost = ok & (st == kern.GRATING_ORDER)
            for s in np.unique(at[lost]):
                n = int(np.count_nonzero(lost & (at == s)))
                out.append(Loss(int(s), rows[int(s)].id, k, w, n, len(px)))
    return out


def issues(model, launcher) -> list[Issue]:
    out = []
    for lo in grating_losses(model, launcher):
        out.append(Issue("Hinweis", Msg(
            "ray_status.grating_order", row=model.labels[lo.surface],
            field=lo.field + 1, wave=lo.wave + 1, n=lo.n_lost,
            total=lo.n_total,
            wl=round(float(model.wavelengths[lo.wave]), 4)), lo.row_id,
            "grating_order"))
    return out


__all__ = ["Loss", "grating_losses", "issues"]
