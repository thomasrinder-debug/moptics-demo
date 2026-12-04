"""Zweilinser: Sammellinse und Zerstreuungslinse.

f1' = 150 mm, f2' = -150 mm, Abstand e = 600 mm, Gegenstand 250 mm vor
der ersten Linse. Erst Schritt für Schritt mit der Abbildungsgleichung,
dann dasselbe mit moptics.
"""

import sys

import matplotlib.pyplot as plt

from _common import finish
from moptics import (
    OpticalSystem, Plane, ThinLens, image_distance, magnification,
    plot_layout, point_source,
)

f1, f2, e, a1 = 150.0, -150.0, 600.0, -250.0


def bildweite(a, f):
    """Abbildungsgleichung 1/a' - 1/a = 1/f' nach a' aufgelöst."""
    return a * f / (a + f)


a1s = bildweite(a1, f1)
a2 = a1s - e
a2s = bildweite(a2, f2)
beta = (a1s / a1) * (a2s / a2)
print(f"L1: a1' = {a1s:.1f} mm, beta1' = {a1s / a1:.2f}")
print(f"L2: a2 = {a2:.1f} mm, a2' = {a2s:.1f} mm, "
      f"beta2' = {a2s / a2:.2f}")
print(f"gesamt: beta' = {beta:.2f}")

s = OpticalSystem("Zweilinser")
s.add(Plane(name="Gegenstand"), -a1)
s.add(ThinLens(f1, name="L1"), e)
s.add(ThinLens(f2, name="L2"), 100.0)
s.add(Plane(name="Bild"))
print(f"moptics: a2' = {image_distance(s, -a1):.1f} mm, "
      f"beta' = {magnification(s, -a1):.2f}")

b = point_source((0, 10.0, 0), 40.0, -a1, n=5, pattern="fan_y")
_, hist = s.trace(b, keep_history=True)
fig, ax = plt.subplots(figsize=(9, 3))
plot_layout(s, hist, ax=ax)
finish(fig, "zweilinser")
if __name__ == "__main__" and "--show" in sys.argv:
    plt.show()
