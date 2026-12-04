"""Gaußstrahl: Fokussierung und Aufweitung eines HeNe-Lasers.

HeNe-Laser λ = 632,8 nm, Strahldurchmesser 0,75 mm (w0 = 0,375 mm an
der Austrittsöffnung). Erst wird er mit einer Linse f' = 100 mm
fokussiert, dann mit einem Kepler-Aufweiter (f1 = 20 mm, f2 = 100 mm)
fünffach aufgeweitet. Die Divergenz sinkt dabei um den Faktor 5.
"""

import sys

import matplotlib.pyplot as plt

from _common import finish
from moptics import (
    GaussBeam, OpticalSystem, Plane, ThinLens, focus_radius,
    plot_beam, propagate,
)

laser = GaussBeam(w0=0.375, wavelength=0.6328, z_waist=0.0)
print(laser)

# 1. Fokussierung 100 mm hinter dem Laser
fok = OpticalSystem("Fokussierung")
fok.add(Plane(name="Laser"), 100.0)
fok.add(ThinLens(100.0, name="L"), 200.0)
fok.add(Plane(name="Schirm"))
p1 = propagate(fok, laser)
w_l = float(laser.w(100.0))
print(f"Fokus exakt:   {p1.beams[1]}")
print(f"Fokus Näherung λf/(πw): {focus_radius(w_l, 100.0) * 1e3:.2f} µm")

# 2. Kepler-Aufweiter
auf = OpticalSystem("Aufweiter")
auf.add(Plane(name="Laser"), 100.0)
auf.add(ThinLens(20.0, name="L1"), 120.0)
auf.add(ThinLens(100.0, name="L2"), 500.0)
auf.add(Plane(name="Schirm"))
p2 = propagate(auf, laser)
aus = p2.beams[2]
print(f"Nach dem Aufweiter: {aus}")
print(f"Divergenz vorher {laser.divergence * 1e3:.3f} mrad, "
      f"nachher {aus.divergence * 1e3:.3f} mrad")

fig, axs = plt.subplots(2, 1, figsize=(9, 6))
plot_beam(p1, ax=axs[0])
axs[0].set_title("Fokussierung mit f' = 100 mm")
plot_beam(p2, ax=axs[1])
axs[1].set_title("Kepler-Aufweiter 5×")
fig.tight_layout()
finish(fig, "gaussstrahl")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
