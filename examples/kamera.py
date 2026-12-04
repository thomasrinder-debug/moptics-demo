"""Industriekamera: Objektiv f' = 25 mm vor einem 2/3-Zoll-Sensor.

Sensor 2448 x 2048 Pixel mit 3,45 um Kantenlänge. Ein Prüfteil von
100 mm Breite soll den Sensor in der Breite füllen. Gesucht sind
Abbildungsmaßstab, Arbeitsabstand, Pixelgröße im Objekt,
Schärfentiefe bei k = 8 und der Radius des Beugungsscheibchens.
"""

import sys

import matplotlib.pyplot as plt

from _common import finish
from moptics import (
    CircularAperture, OpticalSystem, Plane, ThinLens, aperture_data,
    concat, plot_layout, point_source, pupils,
)

f, k, pixel = 25.0, 8.0, 3.45e-3      # mm
breite = 2448 * pixel
beta = -breite / 100.0
a = f * (1 / beta - 1)                # aus 1/a' - 1/a = 1/f'
a_s = f * (1 - beta)
print(f"Sensorbreite {breite:.2f} mm, beta' = {beta:.4f}")
print(f"Arbeitsabstand a = {a:.1f} mm, Bildweite a' = {a_s:.2f} mm")
print(f"Ein Pixel entspricht {pixel / abs(beta) * 1e3:.1f} um "
      f"im Objekt")

kw = k * (1 - beta)                   # wirksame Blendenzahl
dz_s = kw * 2 * pixel                 # Unschärfe 2 Pixel
print(f"k_w = {kw:.2f}, Fokustiefe +/- {dz_s * 1e3:.0f} um, "
      f"Schärfentiefe +/- {dz_s / beta**2:.1f} mm")

# Dasselbe mit moptics, Blende direkt an der Linse
cam = OpticalSystem("Kamera")
cam.add(Plane(name="Prüfteil"), -a)
cam.add(ThinLens(f, CircularAperture(f / k), "Objektiv"), a_s)
cam.add(Plane(CircularAperture(12.0), "Sensor"))
ad = aperture_data(cam, pupils(cam), wavelength=0.55)
print(f"moptics: k_w = {ad.working_f_number:.2f}, "
      f"Airy-Radius {ad.airy_radius * 1e3:.1f} um")

b = concat([point_source((0, y, 0), f / k, -a, n=3, pattern="fan_y")
            for y in (0.0, 50.0)])
_, hist = cam.trace(b, keep_history=True)
fig, ax = plt.subplots(figsize=(9, 3))
plot_layout(cam, hist, ax=ax)
finish(fig, "kamera")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
