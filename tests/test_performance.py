"""Laufzeitmessungen (großzügige Schranken; Werte werden ausgegeben)."""

import os
import runpy
import sys
import time

import numpy as np
import pytest

from conftest import build_achromat
from moptics import Merit, Workspace, collimated, concat, point_source, trace_compiled

EX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                  "examples")
if EX not in sys.path:
    sys.path.insert(0, EX)


def _best(fn, repeat=7):
    ts = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t0)
    return min(ts), float(np.median(ts))


def test_achromat_100k_rays(schott):
    s = build_achromat(schott)
    b = collimated(18, n=182, wavelengths=0.5876)   # 1 + 3·182·183 = 99 919 Strahlen
    assert 99_000 < len(b) < 101_000
    s.trace(b)
    best, med = _best(lambda: s.trace(b), 5)
    print(f"\nAchromat, {len(b)} Strahlen x 6 Flaechen: best {best * 1e3:.1f} ms, "
          f"median {med * 1e3:.1f} ms")
    assert best < 0.060


def test_wideangle_5000_rays():
    ns = runpy.run_path(os.path.join(EX, "weitwinkel.py"), run_name="lib")
    s = ns["build_system"]()
    b = ns["make_bundle"](2500)
    assert len(b) == 5000
    s.trace(b)
    best, med = _best(lambda: s.trace(b))
    print(f"\nWeitwinkel, {len(b)} Strahlen x {len(s)} Flaechen: "
          f"best {best * 1e3:.2f} ms, "
          f"median {med * 1e3:.2f} ms")
    assert best < 0.015


def test_optimization_scenario_1000_traces(schott):
    s = build_achromat(schott)
    b = collimated(18, n=25, wavelengths=0.5876)   # 1951 Strahlen
    cs = s.compile(b.wavelengths)
    merit = Merit(cs, b)
    merit()
    t0 = time.perf_counter()
    for k in range(1000):
        cs.radius[1] = 237.98 + 0.001 * k
        merit()
    dt = time.perf_counter() - t0
    print(f"\n1000 Traces x {len(b)} Strahlen x 6 Flaechen: {dt * 1e3:.0f} ms gesamt, "
          f"{dt:.3f} ms je Trace")
    assert dt < 1.5


def test_polychromatic_overhead(schott):
    s = build_achromat(schott)
    wls = np.linspace(0.4, 0.7, 31)
    b = concat([point_source((0, y, 0), 18, 30, n=20, wavelengths=wls)
                for y in (0, 2, 4, 6)])
    s.trace(b)
    best, med = _best(lambda: s.trace(b), 5)
    print(f"\nPolychromatisch 4 Felder x 31 Wellenlaengen, {len(b)} Strahlen: "
          f"best {best * 1e3:.1f} ms")
    assert best < 0.3
