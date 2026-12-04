"""Lupe aus zwei dünnen Linsen (dev/lupe.m).

Ein Objektpunkt auf der Achse wird von L1 (f = 20 mm) in 20,8 mm Abstand
nahezu kollimiert; L3 (f = 25 mm) bildet in die Bildebene ab. Gezeigt
werden der Strahlengang und die Lage des Bildpunkts. Dazu entsteht eine
drehbare 3D-Ansicht desselben Strahlfächers (out/lupe_3d.html).
"""

import sys

import matplotlib.pyplot as plt

from _common import finish, finish_3d
from moptics import (
    VACUUM, CircularAperture, OpticalSystem, Plane, ThinLens,
    cardinal_points, plot_layout, point_source,
)

sys_ = OpticalSystem("Lupe", ambient=VACUUM)
sys_.add(Plane(name="Objekt"), 20.8, VACUUM)
sys_.add(ThinLens(20.0, CircularAperture(4), "L1"), 232.5)
sys_.add(ThinLens(25.0, CircularAperture(4), "L3"), 23.0)
sys_.add(Plane(CircularAperture(20), "Bild"))
print(sys_)

# Strahlfächer vom Objektpunkt auf L1 (Durchmesser 4 mm in 20,8 mm)
bundle = point_source((0, 0, 0), 3.96, 20.8, n=4, wavelengths=0.5876)
out, hist = sys_.trace(bundle, keep_history=True)
print(out)
print(f"Bildpunkt: Schwerpunkt {out.centroid()} mm, "
      f"RMS-Radius {out.rms_radius() * 1e3:.3f} µm")
print(cardinal_points(sys_))

fig, ax = plt.subplots(figsize=(10, 3.5))
plot_layout(sys_, hist, ax=ax, wavelengths=out.wavelength)
finish(fig, "lupe")
finish_3d(sys_, hist, bundle, "lupe", color_by=None)
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
