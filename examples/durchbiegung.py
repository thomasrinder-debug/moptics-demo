"""Öffnungsfehler und Koma: Durchbiegung und Blendenlage.

Linse aus N-BK7, f' = 100 mm, Mittendicke 5 mm, Blende mit 20 mm
Durchmesser vor der Linse, Objekt im Unendlichen, Feld bis 5 Grad.
1. Durchbiegung: gleiche Brennweite, verschiedene Formfaktoren
   q = (r2 + r1)/(r2 - r1). q = 0 bikonvex, q = 1 plankonvex mit der
   gewölbten Seite zum Objekt, q = -1 umgedreht.
2. Blendenlage: plankonvexe Linse (q = 1), Blende 2 bis 60 mm vor der
   Linse.
Die Koeffizienten (normiert, in µm) sind die Querabweichungen am Rand
der Pupille bzw. am Rand des Feldes.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np

from _common import finish
from moptics import (
    AIR, CircularAperture, GlassCatalog, OpticalSystem, Plane,
    Spherical, cardinal_points, fit_aberrations, lens_radii, stop,
)

bk7 = GlassCatalog("SCHOTT")["N-BK7"]


def linse(q, a=2.0):
    """Linse mit Formfaktor q, Blende im Abstand a davor."""
    r1, r2 = lens_radii(100.0, bk7.nd, q)
    ap = CircularAperture(25.0)
    s = OpticalSystem(f"q = {q}")
    s.add(stop(20.0), a)
    s.add(Spherical(r1, ap), 5.0, bk7)
    s.add(Spherical(r2, ap), 90.0, AIR)
    s.add(Plane(name="Bild"))
    s.set_thickness(2, cardinal_points(s).bfl)   # paraxialer Fokus
    return s


def koeff(s):
    c = fit_aberrations(s, [0.0, 2.5, 5.0], infinite=True)
    return np.array([c.B1, c.B2, c.B3, c.B4, c.B5]) * 1e3


print("Durchbiegung      B1      B2      B3      B4      B5  (µm)")
qs = np.linspace(-1.0, 2.0, 13)
tab = np.array([koeff(linse(q)) for q in qs])
for q, b in zip(qs, tab):
    print(f"q = {q:+5.2f} " + " ".join(f"{x:7.1f}" for x in b))

print("Blendenlage       B1      B2      B3      B4      B5  (µm)")
for a in (2.0, 20.0, 40.0, 60.0):
    b = koeff(linse(1.0, a))
    print(f"a = {a:4.0f} mm " + " ".join(f"{x:7.1f}" for x in b))

fig, ax = plt.subplots(figsize=(6, 3.5))
ax.plot(qs, tab[:, 0], "o-", label="B1 Öffnungsfehler")
ax.plot(qs, tab[:, 1], "s-", label="B2 Koma")
ax.axhline(0.0, color="0.5", lw=0.5)
ax.set_xlabel("Formfaktor q")
ax.set_ylabel("Querabweichung / µm")
ax.legend()
fig.tight_layout()
finish(fig, "durchbiegung")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
