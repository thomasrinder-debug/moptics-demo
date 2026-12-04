"""Astronomisches Fernrohr (Kepler) aus zwei dünnen Linsen.

Objektiv f1 = 500 mm, Okular f2 = 25 mm, Abstand f1 + f2 (afokal).
Vergrößerung Γ = −f1/f2 = −20. Gezeigt wird:
1. Aufbau mit idealen dünnen Linsen und einer Blende am Objektiv.
2. Paraxiale Kontrolle über die Systemmatrix: afokal heißt C = 0,
   Winkelvergrößerung = D (Verhältnis der Strahlwinkel).
3. Strahlengang für 0° und 0,5° Feldwinkel: Das Zwischenbild liegt in
   der gemeinsamen Brennebene, hinter dem Okular ist das Bündel wieder
   parallel, aber 20-mal steiler. Die Austrittspupille liegt f2 hinter
   dem Okular und ist 20-mal kleiner als die Objektivöffnung.
Ausgabe: fernrohr.png (Strahlengang, Zwischenbild) und fernrohr_3d.html.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish, finish_3d
from moptics import (
    AIR, CircularAperture, OpticalSystem, Plane, ThinLens, collimated,
    concat, paraxial_trace, plot_layout, system_matrix,
)

f1, f2 = 500.0, 25.0          # Brennweiten Objektiv, Okular in mm
d_obj = 50.0                  # Objektivöffnung in mm

sys_ = OpticalSystem("Kepler-Fernrohr")
sys_.add(ThinLens(f1, CircularAperture(d_obj), "Objektiv"), f1, AIR)
sys_.add(Plane(CircularAperture(12.0), "Zwischenbild"), f2, AIR)
sys_.add(ThinLens(f2, CircularAperture(14.0), "Okular"), f2, AIR)
sys_.add(Plane(CircularAperture(6.0), "Austrittspupille"))
print(sys_)

# 1. Paraxial: Systemmatrix vom Objektiv bis zum Okular
M = system_matrix(sys_, start=0, stop=2)
print("Systemmatrix Objektiv → Okular:")
print(np.array2string(M, precision=4, suppress_small=True))
print(f"C = {M[1, 0]:.2e} (afokal: 0), "
      f"Winkelvergrößerung D = {M[1, 1]:.1f}, Soll −f1/f2 = {-f1 / f2:.1f}")

# Hauptstrahl unter 0,5° durch die Objektivmitte: Winkel hinter dem Okular
u0 = np.radians(0.5)
y, u = paraxial_trace(sys_, 0.0, u0)
print(f"Feldwinkel {np.degrees(u0):.2f}° → hinter dem Okular "
      f"{np.degrees(u[3]):.2f}°, Zwischenbildhöhe {y[2]:.3f} mm "
      f"(f1·tan = {f1 * np.tan(u0):.3f} mm)")

# 2. Strahlengang: zwei Feldwinkel, Parallelbündel über die Öffnung
bundles = [collimated(d_obj, angle_y=a, n=7, pattern="fan_y",
                      wavelengths=[0.5876], field=k)
           for k, a in enumerate((0.0, 0.5))]
b = concat(bundles)
out, hist = sys_.trace(b, keep_history=True)
alive = out.alive
print(f"{alive.sum()} von {len(b)} Strahlen erreichen die "
      f"Austrittspupille; Radius dort {out.max_radius():.2f} mm "
      f"(Soll d_obj/(2·20) = {d_obj / 40:.2f} mm)")
# Richtung hinter dem Okular: alle Strahlen eines Feldes parallel?
for k, a in enumerate((0.0, 0.5)):
    m = alive & (b.field == k)
    ang = np.degrees(np.arctan2(out.d[m, 1], out.d[m, 2]))
    print(f"Feld {a}°: Austrittswinkel {ang.mean():.3f}° ± "
          f"{ang.std():.1e}°")

fig, ax = plt.subplots(figsize=(11, 3.5))
plot_layout(sys_, hist, ax=ax)
ax.set_title("Kepler-Fernrohr: f1 = 500 mm, f2 = 25 mm, Γ = −20")
finish(fig, "fernrohr")
finish_3d(sys_, hist, b, "fernrohr", color_by="field", lead_in=100.0,
          field_labels=["0°", "0,5°"])
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
