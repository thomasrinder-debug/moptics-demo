"""Mikroskop mit 160-mm-Tubus: Objektiv 10x/0,25 und Okular 10x.

Objektiv f1' = 16 mm, optische Tubuslänge t = 160 mm (Abstand der
Brennpunkte F1' und F2), Okular f2' = 25 mm. Gesucht sind der
Objektabstand für ein Bild im Unendlichen (Bedingung D = 0), die
Gesamtvergrößerung und die Austrittspupille.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    CircularAperture, OpticalSystem, Plane, ThinLens, din_thin_lens,
    din_transfer, plot_layout, point_source, pupils,
)

f1, f2, t, na = 16.0, 25.0, 160.0, 0.25
e = f1 + t + f2

# Von Hand: M0 = L2 T(e) L1, Objektabstand aus D = 0
M0 = din_thin_lens(f2) @ din_transfer(e) @ din_thin_lens(f1)
s = M0[1, 1] / M0[1, 0]
print(f"Objektabstand vor dem Objektiv: {s:.2f} mm")
print(f"Gesamtbrennweite: {1 / M0[1, 0]:.2f} mm")
print(f"Vergrößerung 250 mm * C = {250 * M0[1, 0]:.0f}")
print(f"Auflösung 0,61 lambda/NA = {0.61 * 0.55 / na:.2f} um")

# Dasselbe mit moptics: Objektivfassung als Aperturblende
r = s * na / np.sqrt(1 - na**2)     # Radius, der NA = 0,25 ergibt
m = OpticalSystem("Mikroskop")
m.add(Plane(name="Objekt"), s)
m.add(ThinLens(f1, CircularAperture(2 * r), "Objektiv"), e)
m.add(ThinLens(f2, CircularAperture(20.0), "Okular"), 30.0)
m.add(Plane(name="Auge"))
pp = pupils(m)
print(f"Austrittspupille: Durchmesser {pp.d_xp:.2f} mm, "
      f"{pp.z_xp - m.surface_z()[2]:.1f} mm hinter dem Okular")

b = point_source((0, 0.5, 0), 2 * r, s, n=5, pattern="fan_y")
_, hist = m.trace(b, keep_history=True)
fig, ax = plt.subplots(figsize=(9, 3))
plot_layout(m, hist, ax=ax)
finish(fig, "mikroskop160")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
