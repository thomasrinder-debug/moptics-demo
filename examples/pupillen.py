"""Aperturblende, Pupillen und Vignettierung an zwei dünnen Linsen.

Objekt 80 mm vor L1 (f = 50 mm, Ø 20 mm); Blende Ø 8 mm 20 mm hinter L1;
L2 (f = 40 mm, Ø 16 mm) 30 mm hinter der Blende. Gesucht: welche Fläche
ist die Aperturblende, wo liegen Ein- und Austrittspupille, wie groß ist
die NA, ab welcher Objekthöhe setzt Vignettierung ein?
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    CircularAperture, OpticalSystem, Plane, ThinLens, aperture_data,
    concat, image_distance, paraxial_rays, plot_layout, pupils,
    ray_through_pupil, stop, vignetting,
)

s = OpticalSystem("Zwei Linsen mit Blende")
s.add(Plane(name="Objekt"), 80.0)
s.add(ThinLens(50.0, CircularAperture(20), "L1"), 20.0)
s.add(stop(8.0, name="Blende"), 30.0)
s.add(ThinLens(40.0, CircularAperture(16), "L2"), 1.0)
s.add(Plane(name="Bild"))
# Bildebene in das paraxiale Bild legen
s.set_thickness(3, image_distance(s, 0.0, start=0))
print(s)

pp = pupils(s)
print(pp)
print(aperture_data(s, pp))
print(paraxial_rays(s, 5.0, pp))

h = np.linspace(0, 20, 11)
v = vignetting(s, h, pp)
for hi, vi in zip(h, v):
    print(f"Objekthöhe {hi:5.1f} mm: {100 * vi:5.1f} % frei (Durchmesser)")

# Strahlengang: Rand- und Hauptstrahlen für drei Feldpunkte
fields = [0.0, 5.0, 10.0]
p = np.linspace(-1, 1, 7)
b = concat([ray_through_pupil(pp, f, np.zeros(7), p, field_index=i)
            for i, f in enumerate(fields)])
out, hist = s.trace(b, keep_history=True)
fig, axs = plt.subplots(1, 2, figsize=(13, 4),
                        gridspec_kw={"width_ratios": [3, 1]})
plot_layout(s, hist, ax=axs[0])
for z, d, nm in [(pp.z_ep, pp.d_ep, "EP"), (pp.z_xp, pp.d_xp, "AP")]:
    axs[0].plot([z, z], [-d / 2, d / 2], "k--", lw=1)
    axs[0].text(z, d / 2 + 0.5, nm, ha="center")
axs[1].plot(h, 100 * v, "o-")
axs[1].set_xlabel("Objekthöhe / mm")
axs[1].set_ylabel("freie Pupille / %")
axs[1].grid(True, lw=0.3)
fig.tight_layout()
finish(fig, "pupillen")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
