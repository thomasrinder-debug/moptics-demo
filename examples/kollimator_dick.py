"""Kollimator mit dicker Linse: wo sitzt die Diode wirklich?

Plankonvexe Linse aus N-BK7 mit f' = 11,34 mm (wie die dünne Linse aus
Kapitel 2), Mittendicke 3 mm, die ebene Seite zur Diode. Gerechnet
wird in DIN-Matrizen: Kenngrößen, Abstand Diode - Glas aus D = 0 und
die Wirkung einer Dejustage um 0,1 mm.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    AIR, CircularAperture, Flat, GlassCatalog, OpticalSystem, Plane,
    Spherical, concat, din_cardinal, din_refraction, din_transfer,
    meridional_fan, plot_layout,
)

bk7 = GlassCatalog("SCHOTT")["N-BK7"]
n = bk7.nd
f_soll = 2.0 / np.tan(np.radians(10.0))   # aus Kapitel 2
r = (n - 1) * f_soll                       # plankonvex: f' = r/(n-1)
d = 3.0                                    # Mittendicke
print(f"n_d = {n:.4f}, r = {r:.3f} mm, d = {d} mm")

# Systemmatrix: Planfläche, Glas, Kugelfläche (r < 0 nach DIN)
M = (din_refraction(-r, n, 1.0) @ din_transfer(d)
     @ din_refraction(np.inf, 1.0, n))
k = din_cardinal(M)
print(k)
print(f"Diode {-k.s_EF:.3f} mm vor der Planfläche "
      f"(dünne Linse: {f_soll:.3f} mm)")

# Dejustage: Diode 0,1 mm zu weit weg bzw. zu nah
sig = np.radians(10.0)
for dl in (0.0, 0.1, -0.1):
    Mg = M @ din_transfer(-k.s_EF + dl)
    h1, s1 = Mg @ np.array([0.0, sig])
    if abs(s1) < 1e-12:
        lage = "parallel"
    else:
        lage = f"Schnitt bei {h1 / s1:+.0f} mm"
    print(f"Dejustage {dl:+.1f} mm: D = {Mg[1, 1]:+.5f}, "
          f"h' = {h1:.3f} mm, {lage}")

# Durchrechnung mit moptics (Zemax-Radien: Kugel hat r < 0)
s = OpticalSystem("Kollimator, dicke Linse")
s.add(Plane(name="Diode"), -k.s_EF)
s.add(Flat(CircularAperture(6.0), "R1"), d, bk7)
s.add(Spherical(-r, CircularAperture(6.0), "R2"), 30.0, AIR)
s.add(Plane(name="Schirm"))
b = concat([meridional_fan((0.0, 0.0), a, 1)
            for a in np.linspace(-10, 10, 9)], assign_field=False)
out, hist = s.trace(b, keep_history=True)
fig, ax = plt.subplots(figsize=(8, 3))
plot_layout(s, hist, ax=ax)
ax.set_title("Kollimator mit dicker Linse")
finish(fig, "kollimator_dick")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
