"""Querabweichungspolynom an einer Plankonvexlinse.

Linse N-BK7, f' ≈ 100 mm, Ø 25 mm, Blende Ø 20 mm direkt davor, Objekt
im Unendlichen. Einmal mit der gewölbten Seite zum Objekt (richtig),
einmal umgedreht. Die Koeffizienten B1 … B5 werden an die exakte
Strahldurchrechnung angepasst; die Querabweichungskurven zeigen den
Öffnungsfehler direkt. Unten die Teilbilder der fünf Fehler mit den
Koeffizienten aus Master-Versuch 4 (s bis 3 mm, h = 6 mm).
"""

import sys

import matplotlib.pyplot as plt

from _common import finish
from moptics import (
    AIR, AberrationCoefficients, CircularAperture, Flat, GlassCatalog,
    OpticalSystem, Plane, Spherical, cardinal_points, fit_aberrations,
    plot_aberration_terms, plot_ray_fans, ray_fans, stop,
)

bk7 = GlassCatalog("SCHOTT")["N-BK7"]
r = 51.68                       # f' ≈ 100 mm


def plankonvex(gewoelbt_vorn: bool) -> OpticalSystem:
    s = OpticalSystem("vorn gewölbt" if gewoelbt_vorn else "umgedreht")
    s.add(stop(20.0, name="Blende"), 2.0)
    ap = CircularAperture(25)
    if gewoelbt_vorn:
        s.add(Spherical(r, ap, "R1"), 5.0, bk7)
        s.add(Flat(ap, "R2"), 90.0, AIR)
    else:
        s.add(Flat(ap, "R1"), 5.0, bk7)
        s.add(Spherical(-r, ap, "R2"), 90.0, AIR)
    s.add(Plane(name="Bild"))
    s.set_thickness(2, cardinal_points(s).bfl)    # paraxialer Fokus
    return s


fig, axs = plt.subplots(2, 4, figsize=(13, 6))
for k, vorn in enumerate([True, False]):
    s = plankonvex(vorn)
    c = fit_aberrations(s, [0.0, 2.5, 5.0], infinite=True)
    print(f"--- {s.name} ---")
    print(c)
    fan = ray_fans(s, [0.0, 5.0], infinite=True)
    plot_ray_fans(fan, axs=[axs[0][2 * k:2 * k + 2],
                            axs[1][2 * k:2 * k + 2]])
    axs[0][2 * k].set_title(f"{s.name}, Feld 0°", fontsize=9)
    axs[0][2 * k + 1].set_title(f"{s.name}, Feld 5°", fontsize=9)
fig.tight_layout()
finish(fig, "aberrationen")

# Teilbilder mit den Werten aus Master-Versuch 4 (nicht normiert)
v4 = AberrationCoefficients(A1=-0.00376, A2=-0.2430, B1=-4.08e-4,
                            B2=1.40e-3, B3=-5.43e-4, B4=-4.87e-4,
                            B5=3.27e-5, normalized=False)
fig2, axs2 = plt.subplots(1, 6, figsize=(15, 2.9))
plot_aberration_terms(v4, h=6.0, s_max=3.0, axs=axs2)
axs2[0].set_ylabel("y' / µm")
fig2.tight_layout()
finish(fig2, "aberrationen_teilbilder")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
