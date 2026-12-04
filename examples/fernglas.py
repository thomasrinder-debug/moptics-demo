"""Fernglas 8 x 42 als Kepler-Fernrohr aus zwei dünnen Linsen.

Objektiv f1' = 160 mm, Durchmesser 42 mm; Okular f2' = 20 mm. Die
Prismen, die das Bild aufrichten, sind weggelassen. Gerechnet werden
Systemmatrix (DIN), Winkelvergrößerung, Austrittspupille und die
Feldblende für ein Sehfeld von 7,5 Grad.
"""

import math
import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    CircularAperture, OpticalSystem, Plane, ThinLens, collimated, concat,
    plot_layout, pupils, system_matrix_din,
)

f1, f2, d_obj = 160.0, 20.0, 42.0
e = f1 + f2                         # afokal: C = 0

s = OpticalSystem("Fernglas 8 x 42")
s.add(Plane(name="Eintritt"), 10.0)
s.add(ThinLens(f1, CircularAperture(d_obj), "Objektiv"), e)
s.add(ThinLens(f2, CircularAperture(30.0), "Okular"), 40.0)
s.add(Plane(name="Auge"))

M = system_matrix_din(s)
print("Systemmatrix (DIN):")
print(np.round(M, 4))
print(f"Winkelvergrößerung D = {M[1, 1]:.2f}")

pp = pupils(s, infinite=True)
ap = pp.z_xp - s.surface_z()[2]
print(f"Austrittspupille: Durchmesser {pp.d_xp:.2f} mm, "
      f"{ap:.1f} mm hinter dem Okular")

w = 3.75                            # halbes Sehfeld in Grad
fb = 2 * f1 * math.tan(math.radians(w))
print(f"Feldblende im Zwischenbild: Durchmesser {fb:.1f} mm")
print(f"Sehfeld auf 1000 m: {2000 * math.tan(math.radians(w)):.0f} m")

b = concat([collimated(d_obj, angle_y=a, n=3, pattern="fan_y")
            for a in (0.0, w)])
_, hist = s.trace(b, keep_history=True)
fig, ax = plt.subplots(figsize=(9, 3))
plot_layout(s, hist, ax=ax)
finish(fig, "fernglas")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
