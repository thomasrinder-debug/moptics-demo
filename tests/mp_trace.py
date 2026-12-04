"""Strahldurchrechnung mit hoher Genauigkeit (mpmath) als Schiedsrichter.

Rechnet einzelne Strahlen durch ein CompiledSystem mit ``dps`` Dezimalstellen
(Vorgabe 40). Die Systemdaten (Radien, Dicken, Drehmatrizen, Brechzahlen)
werden exakt aus den float-Werten übernommen; nur die Rechnung ist genauer.
Aperturen werden nicht geprüft. Mit ``until`` endet die Rechnung am
Schnittpunkt dieser Fläche (gestoppter Strahl: p im Schnittpunkt, d die
Richtung davor), sonst an der letzten Fläche.
"""

from __future__ import annotations

import mpmath as mp
import numpy as np

from moptics.surfaces import (
    KIND_CONIC, KIND_CONIC_MIRROR, KIND_MIRROR, KIND_PLANE,
    KIND_SPHERICAL, KIND_THIN_LENS,
)


def _mat(R):
    return [[mp.mpf(float(R[i, j])) for j in range(3)] for i in range(3)]


def _mv(R, v):
    return [R[i][0] * v[0] + R[i][1] * v[1] + R[i][2] * v[2] for i in range(3)]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def trace_ray(cs, p, d, wl=0, dps=40, until=None):
    """Ein Strahl bis zur letzten Fläche (oder ``until``) → (p, d, opl)."""
    with mp.workdps(dps):
        p = [mp.mpf(float(x)) for x in p]
        d = [mp.mpf(float(x)) for x in d]
        opl = mp.mpf(0)
        for i in range(cs.n_surf):
            if i > 0:
                t = [mp.mpf(float(x)) for x in cs.t_vector(i)]
                R = _mat(cs.R[i])
                p = _mv(R, [p[k] - t[k] for k in range(3)])
                d = _mv(R, d)
            k = int(cs.kind[i])
            if k in (KIND_SPHERICAL, KIND_CONIC, KIND_CONIC_MIRROR):
                r = float(cs.radius[i])
                c = mp.mpf(0) if np.isinf(r) else 1 / mp.mpf(r)
                K = mp.mpf(float(cs.conic[i])) if k != KIND_SPHERICAL else 0
                k1 = 1 + K
                A = c * (d[0] ** 2 + d[1] ** 2 + k1 * d[2] ** 2)
                b = c * (d[0] * p[0] + d[1] * p[1] + k1 * d[2] * p[2]) - d[2]
                C = c * (p[0] ** 2 + p[1] ** 2 + k1 * p[2] ** 2) - 2 * p[2]
                if A == 0:
                    tt = -C / (2 * b)
                else:
                    tt = C / (mp.sqrt(b * b - A * C) - b)
                h = [p[j] + tt * d[j] for j in range(3)]
                v = [-c * h[0], -c * h[1], 1 - c * k1 * h[2]]
                nv = mp.sqrt(_dot(v, v))
                nrm = [x / nv for x in v]
            else:
                tt = -p[2] / d[2]
                h = [p[0] + tt * d[0], p[1] + tt * d[1], mp.mpf(0)]
                nrm = [mp.mpf(0), mp.mpf(0), mp.mpf(1)]
            n1 = mp.mpf(float(cs.n[i, wl]))
            n2 = mp.mpf(float(cs.n[i + 1, wl]))
            opl += tt * n1
            p = h
            if until is not None and i == until:
                break
            if k == KIND_PLANE:
                pass
            elif k == KIND_THIN_LENS:
                f = float(cs.focal[i])
                phi = mp.mpf(0) if np.isinf(f) else 1 / mp.mpf(f)
                v = [d[0] / d[2] - phi * h[0], d[1] / d[2] - phi * h[1],
                     mp.mpf(1)]
                nv = mp.sqrt(_dot(v, v))
                d = [x / nv for x in v]
            elif k in (KIND_MIRROR, KIND_CONIC_MIRROR):
                s = 2 * _dot(nrm, d)
                d = [d[j] - s * nrm[j] for j in range(3)]
            else:
                m = n1 / n2
                cs_ = _dot(nrm, d)
                root = mp.sqrt(1 - m * m * (1 - cs_ * cs_))
                d = [m * d[j] + (root - m * cs_) * nrm[j] for j in range(3)]
        return (np.array([float(x) for x in p]),
                np.array([float(x) for x in d]), float(opl))


def errors(cs, p, d, wl, p_test, d_test, opl_test, idx, stopped_at=None,
           dps=40):
    """Größte Abweichung von p, d, opl gegen mp für die Strahlen ``idx``.

    ``stopped_at`` (N,): Fläche des Stopps oder −1 (bis zum Bild)."""
    ep = ed = eo = 0.0
    for k in idx:
        w = 0 if wl is None or cs.n_wl == 1 else int(wl[k])
        until = None
        if stopped_at is not None and stopped_at[k] >= 0:
            until = int(stopped_at[k])
        rp, rd, ro = trace_ray(cs, p[k], d[k], w, dps, until)
        ep = max(ep, float(np.max(np.abs(rp - p_test[k]))))
        ed = max(ed, float(np.max(np.abs(rd - d_test[k]))))
        eo = max(eo, abs(ro - opl_test[k]))
    return ep, ed, eo
