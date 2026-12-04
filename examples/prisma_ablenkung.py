"""TOL-Labor Versuch 1: Brechzahl am 60°-Prisma (Minimalablenkung).

Gleichseitiges Prisma aus N-BK7, Kantenlänge 30 mm, HeNe-Laser
632,8 nm. Das Prisma wird gedreht, gemessen wird die Ablenkung delta
über dem Einfallswinkel eps1 an der ersten Fläche. Aufbau wie in Zemax
mit Coordinate Breaks (Kern K7): Fläche 1 um eps1 gekippt, Fläche 2 an
der brechenden Kante um -60° dagegen. Beide Flächen haben eine
Rechteckapertur 30 mm x 30 mm wie die Prismenflächen; die Apertur von
Fläche 2 ist um -15 mm dezentriert, weil ihr Scheitel an der Kante liegt.
So zeichnet der Designer einen dreiseitigen Prismenkörper.

Ergebnis: Kurve delta(eps1) aus der Strahldurchrechnung, dazu die
Formel; Minimum delta_min und daraus n nach Gl. (7) der Anleitung.
Schreibt außerdem prisma_bk7.mdesign (Prisma im Minimum) nach out/.
"""

import math

import numpy as np
import matplotlib.pyplot as plt

from _common import OUT, finish
from moptics import kern
from moptics.design import fileio
from moptics.design.aperture import rect
from moptics.design.build import build
from moptics.design.document import (Cell, LensDocument, SurfaceRow,
                                     SystemData)
from moptics.materials import GlassCatalog

ALPHA = 60.0          # brechender Winkel in Grad
KANTE = 30.0          # Kantenlänge in mm
WL = 0.6328           # HeNe in µm
GLAS = "N-BK7"


def prisma(eps1: float) -> LensDocument:
    """Prisma, Strahl trifft Fläche 1 in der Mitte unter eps1 (Grad)."""
    rows = [
        SurfaceRow("s0", comment="Laser", thickness=Cell(50.0)),
        SurfaceRow("s1", comment="Blende", thickness=Cell(20.0),
                   is_stop=True),
        SurfaceRow("s2", kind="COORDBRK", comment="Drehung eps1",
                   tilt_x=Cell(eps1)),
        SurfaceRow("s3", comment="Fläche 1", glass=Cell(GLAS),
                   aperture=rect(KANTE / 2, KANTE / 2)),
        SurfaceRow("s4", kind="COORDBRK", comment="zur Kante",
                   decenter_y=Cell(KANTE / 2), tilt_x=Cell(-ALPHA)),
        SurfaceRow("s5", comment="Fläche 2", thickness=Cell(300.0),
                   aperture=rect(KANTE / 2, KANTE / 2,
                                 decenter_y=-KANTE / 2)),
        SurfaceRow("s6", comment="Schirm"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=0.75,
                    field_type="HEIGHT", fields=[(0.0, 1.0)],
                    wavelengths=[(WL, 1.0)])
    return LensDocument(f"Prisma {GLAS} 60°, eps1 = {eps1:.1f}°", sd,
                        rows)


def ablenkung(eps1: float) -> float:
    """Ablenkung in Grad aus der Durchrechnung, NaN ohne Austritt."""
    model = build(prisma(eps1), engine="kern")
    if not model.ok:
        raise RuntimeError(model.errors)
    cs = model.compiled
    res = kern.trace(cs, [0.0, 0.0, 0.0], [0.0, 0.0, 1.0],
                     engine="kern")
    if not res.alive[0]:
        return math.nan
    gv = kern.global_vertices(cs)[cs.n_surf - 1]
    d = gv.rotation @ res.d[0]
    return math.degrees(math.atan2(math.hypot(d[0], d[1]), d[2]))


def formel(eps1, n):
    """delta = eps1 + arcsin(n sin(alpha - arcsin(sin eps1 / n))) - alpha"""
    e = np.radians(eps1)
    a = math.radians(ALPHA)
    s = n * np.sin(a - np.arcsin(np.sin(e) / n))
    with np.errstate(invalid="ignore"):
        return np.degrees(e + np.arcsin(s) - a)


n = float(GlassCatalog("SCHOTT")[GLAS](WL))
eps = np.arange(0.0, 90.01, 0.25)
delta = np.array([ablenkung(e) for e in eps])
delta_f = formel(eps, n)

k = np.nanargmin(delta)
d_min = delta[k]
n_aus = (math.sin(math.radians((d_min + ALPHA) / 2))
         / math.sin(math.radians(ALPHA / 2)))
d_min_f = 2 * math.degrees(math.asin(n * math.sin(
    math.radians(ALPHA / 2)))) - ALPHA
eps_gr = math.degrees(math.asin(n * math.sin(
    math.radians(ALPHA) - math.asin(1 / n))))
abw = np.nanmax(np.abs(delta - delta_f))

print(f"n({GLAS}, {WL * 1000:.1f} nm) aus Katalog: {n:.5f}")
print(f"delta_min Strahl:  {d_min:.3f}° bei eps1 = {eps[k]:.2f}°")
print(f"delta_min Formel:  {d_min_f:.3f}° bei eps1 = "
      f"{(d_min_f + ALPHA) / 2:.2f}°")
print(f"n aus delta_min (Gl. 7): {n_aus:.5f}")
print(f"Austritt erst ab eps1 = {eps_gr:.2f}° (sonst Totalreflexion)")
print(f"größte Abweichung Strahl/Formel: {abw:.2e}°")

fig, ax = plt.subplots(figsize=(7, 4.5))
ax.plot(eps, delta_f, color="0.6", lw=3, label="Formel")
ax.plot(eps, delta, "C0", lw=1.2, label="Strahldurchrechnung (Kern)")
ax.axvspan(0, eps_gr, color="C3", alpha=0.08)
ax.text(eps_gr / 2, 70, "Totalreflexion\nan Fläche 2",
        ha="center", va="center", color="C3", fontsize=9)
ax.plot(eps[k], d_min, "o", color="C1")
ax.annotate(rf"$\delta_{{min}}$ = {d_min:.2f}°"
            + "\n" + rf"$\varepsilon_1$ = {eps[k]:.1f}°"
            + "\n" + rf"$n'$ = {n_aus:.4f}",
            (eps[k], d_min), (eps[k] + 6, d_min + 14),
            arrowprops=dict(arrowstyle="->", color="0.3"), fontsize=9)
ax.set_xlim(0, 90)
ax.set_ylim(30, 80)
ax.set_xlabel(r"Einfallswinkel $\varepsilon_1$ in Grad")
ax.set_ylabel(r"Ablenkung $\delta$ in Grad")
ax.set_title(f"60°-Prisma {GLAS}, $\\lambda$ = {WL * 1000:.1f} nm")
ax.grid(True, alpha=0.3)
ax.legend(loc="upper right")
finish(fig, "prisma_ablenkung")

fileio.save(prisma(round(float(eps[k]), 2)), f"{OUT}/prisma_bk7.mdesign")
print(f"Designer-Datei: {OUT}/prisma_bk7.mdesign")
