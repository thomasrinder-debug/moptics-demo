"""Mikroskop aus drei dünnen Linsen (dev/microscope.m).

Objektiv L1 (f = 4,334 mm), Tubuslinse L2 (f = 7,480 mm) und Okular L3
(f = 23 mm). Ein Objektpunkt 0,1 mm neben der Achse wird abgebildet; das
Beispiel zeigt Strahlengang, Zwischenbild und Gesamtvergrößerung, dazu
eine drehbare 3D-Ansicht (out/mikroskop_3d.html).
"""

import sys

import matplotlib.pyplot as plt

from _common import finish, finish_3d
from moptics import (
    VACUUM, CircularAperture, OpticalSystem, Plane, ThinLens,
    image_distance, magnification, plot_layout, point_source,
)

sys_ = OpticalSystem("Mikroskop", ambient=VACUUM)
sys_.add(Plane(name="Objekt"), 5.0, VACUUM)
sys_.add(ThinLens(4.33369, CircularAperture(4), "L1"), 40.0)
sys_.add(ThinLens(7.47967, CircularAperture(4), "L2"), 4.0)
sys_.add(ThinLens(23.0, CircularAperture(4), "L3"), 23.0)
sys_.add(Plane(CircularAperture(8), "Bild"))
print(sys_)

bundle = point_source((0, 0.1, 0), 3.96, 5.0, n=4)
out, hist = sys_.trace(bundle, keep_history=True)
print(out)
print(f"Bildpunkt: Schwerpunkt {out.centroid()} mm, "
      f"RMS-Radius {out.rms_radius() * 1e3:.3f} µm")

# Zwischenbild hinter L1 und Maßstab (paraxial)
s1 = image_distance(sys_, 5.0, start=1, stop=1)
print(f"Zwischenbild hinter L1: {s1:.3f} mm, Maßstab "
      f"{magnification(sys_, 5.0, start=1, stop=1):.3f}")
print(f"Gesamtmaßstab L1–L3: {magnification(sys_, 5.0):.3f}")

fig, ax = plt.subplots(figsize=(10, 3.5))
plot_layout(sys_, hist, ax=ax, wavelengths=out.wavelength)
finish(fig, "mikroskop")
finish_3d(sys_, hist, bundle, "mikroskop", color_by=None)
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
