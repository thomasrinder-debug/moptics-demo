"""Feldfehler einer Einzellinse: Astigmatismus, Bildfeldwölbung,
Verzeichnung.

Plankonvexe Linse aus N-BK7 (f' = 100 mm, gewölbte Seite vorn),
Blende mit 20 mm Durchmesser im Abstand a vor der Linse, Objekt im
Unendlichen, Feld bis 5 Grad. Aus den Koeffizienten des Polynoms
folgen die Lagen der tangentialen (T) und sagittalen (S) Bildschale
und der Petzvalschale am Rand des Feldes sowie die Verzeichnung.
Zum Vergleich die Petzvalformel für eine dünne Linse.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    AIR, CircularAperture, Flat, GlassCatalog, OpticalSystem, Plane,
    Spherical, cardinal_points, fit_aberrations, ray_fans,
    plot_ray_fans, stop,
)

bk7 = GlassCatalog("SCHOTT")["N-BK7"]


def linse(a):
    ap = CircularAperture(25.0)
    s = OpticalSystem(f"Blende {a:.0f} mm vor der Linse")
    s.add(stop(20.0), a)
    s.add(Spherical(51.68, ap), 5.0, bk7)
    s.add(Flat(ap), 90.0, AIR)
    s.add(Plane(name="Bild"))
    s.set_thickness(2, cardinal_points(s).bfl)
    return s


for a in (2.0, 40.0):
    s = linse(a)
    f = cardinal_points(s).efl
    k = f / 20.0                       # Blendenzahl
    c = fit_aberrations(s, [0.0, 2.5, 5.0], infinite=True)
    # Querabweichung A am Pupillenrand -> Längsabweichung 2 k A
    zt = 2 * k * (3 * c.B3 + c.B4)
    zs = 2 * k * (c.B3 + c.B4)
    zp = 2 * k * c.B4
    print(f"--- {s.name}")
    print(f"Bildschalen bei 5 Grad: T {zt:+.3f} mm, S {zs:+.3f} mm, "
          f"Petzval {zp:+.3f} mm")
    print(f"Verzeichnung: {100 * c.B5 / c.A2:+.3f} %")

y = f * np.tan(np.radians(5.0))
print(f"Petzvalformel y^2/(2 n f'): {-y**2 / (2 * bk7.nd * f):+.3f} mm")

fan = ray_fans(linse(2.0), [0.0, 5.0], infinite=True)
fig, axs = plt.subplots(2, 2, figsize=(8, 6))
plot_ray_fans(fan, axs=axs)
fig.tight_layout()
finish(fig, "feldfehler")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
