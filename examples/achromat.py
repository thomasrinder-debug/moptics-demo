"""Achromat N-SK4 / LF5 (dev/testAchromatOB.m).

Ein Randstrahl in 3 mm Höhe läuft parallel zur Achse; seine Höhe in der
Bildebene wird über der Wellenlänge aufgetragen (Farbquerfehler des
Randstrahls). Dazu neu: paraxiale Kardinalpunkte und Farblängsfehler.
Der Strahlengang für drei Wellenlängen entsteht auch als drehbare
3D-Ansicht (out/achromat_3d.html).
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish, finish_3d
from moptics import (
    AIR, CircularAperture, GlassCatalog, OpticalSystem, Plane, RayBundle,
    Spherical, cardinal_points, collimated, longitudinal_chromatic,
    plot_layout,
)

schott = GlassCatalog("SCHOTT")

sys_ = OpticalSystem("Achromat")
sys_.add(Plane(name="Objekt"), 30.0, AIR)
sys_.add(Spherical(237.9819, CircularAperture(20), "S1"), 25.0,
         schott["N-SK4"])
sys_.add(Spherical(-52.9381, CircularAperture(20), "S2"), 1.82, AIR)
sys_.add(Spherical(-50.3221, CircularAperture(20), "S3"), 2.5,
         schott["LF5"])
sys_.add(Spherical(-448.8330, CircularAperture(20), "S4"), 227.5897, AIR)
sys_.add(Plane(CircularAperture(10), "Bild"))
print(sys_)

# Randstrahl bei y = 3 mm über der Wellenlänge, ein Durchlauf
wl = np.round(np.arange(0.38, 0.781, 0.01), 3)
p0 = np.tile([[0.0, 3.0, 0.0]], (len(wl), 1))
bundle = RayBundle(p0, [[0, 0, 1]], wl)
out = sys_.trace(bundle)
h = out.p[:, 1]
print(f"Bildhöhe des Randstrahls: min {h.min() * 1e3:.2f} µm bei "
      f"{wl[np.argmin(h)]:.2f} µm, max {h.max() * 1e3:.2f} µm")

cp = cardinal_points(sys_)
print(cp)
bfl = longitudinal_chromatic(sys_, wl)
print(f"Farblängsfehler: Schnittweite {bfl.min():.4f} … {bfl.max():.4f} "
      f"mm, Spanne {(bfl.max() - bfl.min()) * 1e3:.1f} µm")

fig, axs = plt.subplots(1, 3, figsize=(14, 4))
b2 = collimated(18, n=4, wavelengths=[0.45, 0.55, 0.65])
out2, hist = sys_.trace(b2, keep_history=True)
plot_layout(sys_, hist, ax=axs[0], wavelengths=out2.wavelength)
axs[1].plot(wl, h * 1e3, "o-", ms=3)
axs[1].set_xlabel("λ / µm")
axs[1].set_ylabel("y(Bild) / µm")
axs[1].set_title("Randstrahl y = 3 mm")
axs[1].grid(True, lw=0.3)
axs[2].plot(wl, bfl - bfl[wl == 0.55][0], "o-", ms=3)
axs[2].set_xlabel("λ / µm")
axs[2].set_ylabel("Δ Schnittweite / mm")
axs[2].set_title("Farblängsfehler (paraxial)")
axs[2].grid(True, lw=0.3)
fig.tight_layout()
finish(fig, "achromat")
finish_3d(sys_, hist, b2, "achromat", color_by="wavelength", lead_in=30.0)
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
