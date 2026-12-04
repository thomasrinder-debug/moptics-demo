"""Die Laserdiode aus dem Kollimator-Beispiel als Gaußstrahl.

Wellenlänge 650 nm, halber Divergenzwinkel 10 Grad (in einer Richtung;
echte Laserdioden strahlen elliptisch ab). Daraus folgt die Taille an
der Diode. Kollimiert wird mit der plankonvexen Linse aus Kapitel 3
(f' = 11,34 mm), die Diode steht in deren Brennpunkt. Danach:
1. Taille, Rayleigh-Länge und Divergenz hinter dem Kollimator,
2. Wirkung einer Dejustage um 0,1 mm,
3. Fokussierung mit einer Linse f' = 50 mm.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    AIR, Flat, GaussBeam, GlassCatalog, OpticalSystem, Plane,
    Spherical, ThinLens, cardinal_points, focus_radius, plot_beam,
    propagate,
)

lam = 0.65                                 # µm
theta = np.radians(10.0)                   # halber Divergenzwinkel
w0 = lam * 1e-3 / (np.pi * theta)          # mm
diode = GaussBeam(w0=w0, wavelength=lam, z_waist=0.0)
print(f"Diode: w0 = {w0 * 1e3:.2f} µm, z_R = {diode.z_r * 1e3:.2f} µm")

bk7 = GlassCatalog("SCHOTT")["N-BK7"]


def kollimator(dl):
    """Diode im Brennpunkt der Planfläche, um dl verschoben."""
    s = OpticalSystem("Kollimator")
    s.add(Plane(name="Diode"), 10.0)
    s.add(Flat(name="R1"), 3.0, bk7)
    s.add(Spherical(-5.862, name="R2"), 20000.0, AIR)
    s.add(Plane(name="Schirm"))
    s.set_thickness(0, -cardinal_points(s, lam, 1, 2).ffl + dl)
    return s


for dl in (0.1, 0.0):
    p = propagate(kollimator(dl), diode)
    b = p.beams[2]                         # Strahl hinter der Linse
    z_l = p.z_surfaces[2]
    print(f"Dejustage {dl:.1f} mm: w0 = {b.w0:.3f} mm, "
          f"{b.z_waist - z_l:+.0f} mm hinter der Linse")
    print(f"    z_R = {b.z_r / 1e3:.2f} m, "
          f"Divergenz {b.divergence * 1e3:.3f} mrad")

w_l = b.w0                                 # justierter Kollimator
print(f"Fokus mit f' = 50 mm: w0 = "
      f"{focus_radius(w_l, 50.0, lam) * 1e3:.2f} µm")

fok = OpticalSystem("Fokussierung")
fok.add(Plane(name="Linse"), 0.0)
fok.add(ThinLens(50.0), 80.0)
fok.add(Plane(name="Schirm"))
pf = propagate(fok, GaussBeam(w_l, lam, 0.0))
fig, ax = plt.subplots(figsize=(7, 3))
plot_beam(pf, ax=ax)
finish(fig, "laserdiode")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
