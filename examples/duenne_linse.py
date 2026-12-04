"""Modell der dünnen Linse mit Dezentrierung (dev/testThinLensModel.m).

Drei dünne Linsen (f = 60, 10, 23 mm); die dritte ist um 4 mm in y
dezentriert. Fünf parallele Strahlen unter −5° zur Achse starten bei
y = 0 … 4 mm. Gezeigt wird, wie der Strahlengang auf die Dezentrierung
reagiert; die 3D-Ansicht (out/duenne_linse_3d.html) zeigt dazu ein
Parallelbündel Ø 4 mm um y = 2 mm unter demselben Winkel.
"""

import sys

import matplotlib.pyplot as plt

from _common import finish, finish_3d
from moptics import (
    VACUUM, CircularAperture, OpticalSystem, Plane, ThinLens,
    collimated, meridional_fan, plot_layout,
)

sys_ = OpticalSystem("Dünne Linsen", ambient=VACUUM)
sys_.add(Plane(name="Objekt"), 60.0, VACUUM)
sys_.add(ThinLens(60.0, CircularAperture(20), "L1"), 70.0)
sys_.add(ThinLens(10.0, CircularAperture(20), "L2"), 8.0)
sys_.add(ThinLens(23.0, CircularAperture(20), "L3"), 23.0,
         decenter=(0.0, 4.0))
sys_.add(Plane(CircularAperture(30), "Bild"))
print(sys_)

bundle = meridional_fan((0.0, 4.0), angle=-5.0, n=5)
out, hist = sys_.trace(bundle, keep_history=True)
print(out)
for k in range(len(out)):
    print(f"Strahl {k}: y_Bild = {out.p[k, 1]:+.4f} mm, "
          f"Richtung {out.d[k]}")

fig, ax = plt.subplots(figsize=(10, 4))
plot_layout(sys_, hist, ax=ax, wavelengths=out.wavelength, show_axes=True)
finish(fig, "duenne_linse")

# 3D: Parallelbündel Ø 4 mm um y = 2 mm, −5° zur Achse
b3 = collimated(4.0, angle_y=-5.0, n=4)
b3.p[:, 1] += 2.0
_, hist3 = sys_.trace(b3, keep_history=True)
finish_3d(sys_, hist3, b3, "duenne_linse", color_by=None, lead_in=20.0)
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
