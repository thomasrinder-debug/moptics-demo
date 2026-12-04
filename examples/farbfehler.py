"""Farbfehler: Auslegung eines Achromaten und Vergleich mit der Linse.

1. Brechkraftaufteilung eines dünnen Achromaten aus den Abbe-Zahlen
   (phi1/nu1 + phi2/nu2 = 0) für N-BK7 und N-F2, f' = 100 mm.
2. Farblängsfehler (Lage des Brennpunkts über der Wellenlänge) der
   Einzellinse und des gerechneten Achromaten, beide als dicke Linsen
   durchgerechnet.
3. Nachkorrektur: Die dicken Linsen verschieben die Korrektur. Der
   letzte Radius wird so nachgestellt, dass F und C wieder in einem
   Punkt fokussieren.
4. Farbquerfehler: Hauptstrahlhöhe bei F und C gegenüber d.
"""

import sys

import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import brentq

from _common import finish
from moptics import (
    AIR, CircularAperture, Flat, GlassCatalog, OpticalSystem, Plane,
    Spherical, achromat_powers, cardinal_points, focal_shift,
    lateral_color, lens_radii, plot_focal_shift, stop,
)

schott = GlassCatalog("SCHOTT")
krone, flint = schott["N-BK7"], schott["N-F2"]
f = 100.0
f1, f2 = achromat_powers(f, krone.vd, flint.vd)
print(f"nu1 = {krone.vd:.2f}, nu2 = {flint.vd:.2f}")
print(f"f1 = {f1:.2f} mm (Krone), f2 = {f2:.2f} mm (Flint)")

# Kittachromat: Kronlinse bikonvex, Flintlinse teilt die Kittfläche
ra, rb = lens_radii(f1, krone.nd, 0.0)
rc = 1.0 / (1.0 / rb - 1.0 / (f2 * (flint.nd - 1.0)))
print(f"Radien: {ra:.2f}, {rb:.2f}, {rc:.2f} mm")
ap = CircularAperture(25)


def achromat(r3=rc, name="Achromat N-BK7/N-F2"):
    s = OpticalSystem(name)
    s.add(stop(20.0, name="Blende"), 2.0)
    s.add(Spherical(ra, ap, "R1"), 6.0, krone)
    s.add(Spherical(rb, ap, "R2"), 2.5, flint)
    s.add(Spherical(r3, ap, "R3"), 90.0, AIR)
    s.add(Plane(name="Bild"))
    s.set_thickness(3, cardinal_points(s).bfl)
    return s


def einzellinse():
    r1, _ = lens_radii(f, krone.nd, 1.0)
    s = OpticalSystem("Einzellinse N-BK7")
    s.add(stop(20.0, name="Blende"), 2.0)
    s.add(Spherical(r1, ap, "R1"), 5.0, krone)
    s.add(Flat(ap, "R2"), 90.0, AIR)
    s.add(Plane(name="Bild"))
    s.set_thickness(2, cardinal_points(s).bfl)
    return s


def f_minus_c(c3):
    """Fokuslage F minus C in mm für die Krümmung c3 = 1/R3."""
    return np.diff(focal_shift(achromat(1 / c3), [0.6563, 0.4861]))[0]


c3 = brentq(f_minus_c, 1 / rc - 0.01, 1 / rc + 0.01)
rk = 1 / c3
print(f"Nachkorrektur: R3 = {rc:.2f} mm -> {rk:.2f} mm")

wl = np.linspace(0.45, 0.70, 51)
fig, axs = plt.subplots(1, 2, figsize=(10, 4))
systeme = [einzellinse(), achromat(),
           achromat(rk, "Achromat nachkorrigiert")]
for k, s in enumerate(systeme):
    cp = cardinal_points(s)
    dz = focal_shift(s, wl, reference=0.5876)
    lc = lateral_color(s, 3.0, [0.4861, 0.6563], infinite=True,
                       reference=0.5876)
    fc = np.interp([0.4861, 0.6563], wl, dz)
    print(f"{s.name}: f' = {cp.efl:.2f} mm")
    print(f"  Fokus F - C {(fc[0] - fc[1]) * 1e3:.0f} µm, "
          f"Farbquerfehler 3 Grad (F, C): "
          f"{lc[0] * 1e3:+.2f}, {lc[1] * 1e3:+.2f} µm")
    if k < 2:
        plot_focal_shift(wl, dz, ax=axs[0], label=s.name)
    if k > 0:
        plot_focal_shift(wl, dz, ax=axs[1], label=s.name)
axs[0].set_title("Einzellinse und Achromat")
axs[1].set_title("Achromat vor und nach der Nachkorrektur")
for ax in axs:
    for w in (0.4861, 0.6563):
        ax.axhline(w, color="0.6", lw=0.6, ls="--")
fig.tight_layout()
finish(fig, "farbfehler")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
