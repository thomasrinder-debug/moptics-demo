"""Planplatte im konvergenten Bündel.

Eine ideale Linse (f' = 100 mm) fokussiert ein paralleles Bündel. Eine
Platte aus N-BK7 (d = 10 mm) im Strahlengang verschiebt den Fokus nach
hinten, paraxial um d (1 - 1/n). Die Randstrahlen werden stärker
verschoben als die achsnahen: Die Platte erzeugt selbst einen
Öffnungsfehler.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    AIR, Flat, GlassCatalog, OpticalSystem, Plane, ThinLens,
    meridional_fan, plot_layout,
)

bk7 = GlassCatalog("SCHOTT")["N-BK7"]
d = 10.0

s = OpticalSystem("Planplatte")
s.add(Plane(name="Eintritt"), 10.0)
s.add(ThinLens(100.0, name="Linse"), 40.0)
s.add(Flat(name="Platte vorn"), d, bk7)
s.add(Flat(name="Platte hinten"), 60.0, AIR)
s.add(Plane(name="Bild"))

print(f"paraxial: Versatz d (1 - 1/n) = {d * (1 - 1 / bk7.nd):.3f} mm")

# Schnittpunkt mit der Achse für Strahlen verschiedener Höhe
h = np.array([5.0, 10.0, 15.0, 20.0])
out = s.trace(meridional_fan((5.0, 20.0), 0.0, 4))
z_bild = s.surface_z()[4]
z_achse = z_bild - out.p[:, 1] / (out.d[:, 1] / out.d[:, 2])
for hi, z in zip(h, z_achse):
    print(f"Strahlhöhe {hi:4.1f} mm: Achsenschnitt bei "
          f"z = {z:.3f} mm, Versatz {z - 110.0:.3f} mm")

b = meridional_fan((-20.0, 20.0), 0.0, 9)
_, hist = s.trace(b, keep_history=True)
fig, ax = plt.subplots(figsize=(9, 3))
plot_layout(s, hist, ax=ax)
finish(fig, "planplatte")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
