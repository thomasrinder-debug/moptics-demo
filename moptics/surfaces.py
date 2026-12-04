"""Optische Flächen in lokalen Koordinaten (Scheitel im Ursprung, Normale z).

Alle Methoden sind über die Strahlen vektorisiert: ``p`` und ``d`` haben die
Form (N, 3), Brechzahlen ``n1``, ``n2`` sind Skalare oder Arrays (N,).

Vorzeichenkonvention (wie in der Matlab-Toolbox, Zemax-üblich):
Licht läuft in +z; Krümmungsradius r > 0, wenn der Krümmungsmittelpunkt
rechts vom Scheitel (bei +z) liegt. Die Flächennormale zeigt stets in +z.
Konikkonstante K: 0 Kugel, −1 Paraboloid, < −1 Hyperboloid, −1 < K < 0
Ellipsoid (prolat), K > 0 Ellipsoid (oblat).

Die Flächenklassen dienen dem Aufbau und dem Zeichnen. Der schnelle
Strahldurchgang läuft über :mod:`moptics.compiled` auf reinen Arrays; die
Methoden hier sind die lesbare Referenz derselben Formeln.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# Typcodes für das kompilierte System
KIND_PLANE = 0
KIND_SPHERICAL = 1
KIND_CONIC = 2
KIND_FLAT = 3
KIND_MIRROR = 4
KIND_CONIC_MIRROR = 5
KIND_THIN_LENS = 6
KIND_COORD_BREAK = 7     # K7: nur Lagewechsel
KIND_GRATING = 8         # K9a: Strichgitter, brechend
KIND_GRATING_MIRROR = 9  # K9a: Reflexionsgitter
KIND_ABCD = 10           # K9a: ABCD-Fläche (Black Box)

AP_NONE = 0
AP_CIRCULAR = 1
AP_ANNULAR = 2
AP_RECT = 3

_T_EPS = -1e-12  # Toleranz für t >= 0 (Strahl startet auf der Fläche)


# ---------------------------------------------------------------------------
# Aperturen
# ---------------------------------------------------------------------------
class Aperture:
    """Basisklasse. ``contains(x, y)`` liefert ein bool-Array."""

    kind: int = AP_NONE
    a: float = 0.0  # Außenradius bzw. halbe Breite
    b: float = 0.0  # Innenradius bzw. halbe Höhe

    def contains(self, x, y):
        raise NotImplementedError

    @property
    def radius(self) -> float:
        """Größter Abstand von der Achse, der noch innerhalb liegt (Zeichnen)."""
        return self.a


@dataclass
class CircularAperture(Aperture):
    """Kreisblende mit Durchmesser ``diameter``."""

    diameter: float

    def __post_init__(self):
        self.kind = AP_CIRCULAR
        self.a = self.diameter / 2.0
        self.b = 0.0

    def contains(self, x, y):
        return x * x + y * y <= self.a * self.a


@dataclass
class AnnularAperture(Aperture):
    """Ringblende: durchlässig für inner_diameter/2 ≤ ρ ≤ diameter/2."""

    diameter: float
    inner_diameter: float

    def __post_init__(self):
        self.kind = AP_ANNULAR
        self.a = self.diameter / 2.0
        self.b = self.inner_diameter / 2.0

    def contains(self, x, y):
        rq = x * x + y * y
        return (rq >= self.b * self.b) & (rq <= self.a * self.a)


@dataclass
class RectangularAperture(Aperture):
    """Rechteckblende mit Breite (x) und Höhe (y)."""

    width: float
    height: float

    def __post_init__(self):
        self.kind = AP_RECT
        self.a = self.width / 2.0
        self.b = self.height / 2.0

    def contains(self, x, y):
        return (np.abs(x) <= self.a) & (np.abs(y) <= self.b)

    @property
    def radius(self) -> float:
        return math.hypot(self.a, self.b)


def _as_aperture(aperture) -> Aperture | None:
    """Zahl → Kreisblende mit diesem Durchmesser."""
    if aperture is None or isinstance(aperture, Aperture):
        return aperture
    return CircularAperture(float(aperture))


# ---------------------------------------------------------------------------
# Vektorielle Grundformeln (Referenz, identisch zu lib/*.m)
# ---------------------------------------------------------------------------






# ---------------------------------------------------------------------------
# Flächen
# ---------------------------------------------------------------------------
class Surface:
    """Basisklasse aller Flächen."""

    kind: int = KIND_PLANE
    refractive: bool = False  # ändert die Richtung durch Brechung
    reflective: bool = False  # Spiegel
    radius: float = math.inf
    conic: float = 0.0
    focal_length: float = math.inf
    # K9a: Zusatzparameter (Gitter T, M; ABCD Ax … Dy)
    params: tuple = (0.0,) * 8

    def __init__(self, aperture=None, name: str = ""):
        self.aperture: Aperture | None = _as_aperture(aperture)
        self.name = name or type(self).__name__

    # --- Geometrie -------------------------------------------------------


    def sag(self, r):
        """Pfeilhöhe z(ρ) für das Profil."""
        return np.zeros_like(np.asarray(r, dtype=float))

    def sag_grid(self, x, y):
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        return self.sag(np.sqrt(x * x + y * y))

    # --- Durchgang (Referenz, nicht der schnelle Pfad) ----------------------

    # --- Darstellung --------------------------------------------------------
    @property
    def semi_diameter(self) -> float | None:
        return None if self.aperture is None else self.aperture.radius

    def __repr__(self) -> str:
        ap = "" if self.aperture is None else f", {self.aperture}"
        return f"{type(self).__name__}({self.name!r}{ap})"




class Plane(Surface):
    """Reine Geometrieebene: Objekt-/Bildebene oder Blende (mit Apertur)."""

    kind = KIND_PLANE

    def __init__(self, aperture=None, name: str = "Ebene"):
        super().__init__(aperture, name)



def stop(diameter: float, inner_diameter: float | None = None,
         name: str = "Blende") -> Plane:
    """Blende als Ebene mit Kreis- oder Ringapertur."""
    if inner_diameter is None:
        return Plane(CircularAperture(diameter), name)
    return Plane(AnnularAperture(diameter, inner_diameter), name)


Stop = stop


class Spherical(Surface):
    """Brechende Kugelfläche mit Radius r (r = inf → Planfläche)."""

    kind = KIND_SPHERICAL
    refractive = True

    def __init__(self, radius: float, aperture=None, name: str = "Kugel"):
        super().__init__(aperture, name)
        self.radius = math.inf if radius is None else float(radius)
        if not math.isfinite(self.radius):
            self.kind = KIND_FLAT



    def sag(self, r):
        """lib/spherical_fxy.m: z = R − sign(R) √(R² − ρ²)."""
        rho = np.asarray(r, dtype=float)
        if self.kind == KIND_FLAT:
            return np.zeros_like(rho)
        R = self.radius
        with np.errstate(invalid="ignore"):
            s = np.sqrt(R * R - rho * rho)
        return R - np.sign(R) * s


class Flat(Spherical):
    """Brechende Planfläche (eigene Schnittformel, lib/flat_surfaceHitPoint.m)."""

    kind = KIND_FLAT

    def __init__(self, aperture=None, name: str = "Planfläche"):
        Surface.__init__(self, aperture, name)
        self.radius = math.inf


def conic_sag(R: float, K: float, rho):
    """lib/conic_fxy.m: z = (R − sign(R) √(R² − (1+K) ρ²))/(1+K); K = −1: ρ²/(2R)."""
    rho = np.asarray(rho, dtype=float)
    if not math.isfinite(R):
        return np.zeros_like(rho)
    if K == -1.0:
        return rho * rho / (2.0 * R)
    with np.errstate(invalid="ignore"):
        s = np.sqrt(R * R - (1.0 + K) * rho * rho)
    return (R - np.sign(R) * s) / (1.0 + K)




class Conic(Surface):
    """Brechender Kegelschnitt (Matlab StandardRefractiveSurface)."""

    kind = KIND_CONIC
    refractive = True

    def __init__(self, radius: float, conic: float = 0.0, aperture=None,
                 name: str = "Kegelschnitt"):
        super().__init__(aperture, name)
        self.radius = math.inf if radius is None else float(radius)
        self.conic = float(conic)
        if not math.isfinite(self.radius):
            self.kind = KIND_FLAT



    def sag(self, r):
        return conic_sag(self.radius, self.conic, r)


class Mirror(Surface):
    """Planspiegel. Nach dem Spiegel läuft das Licht in −z der lokalen Fläche."""

    kind = KIND_MIRROR
    reflective = True

    def __init__(self, aperture=None, name: str = "Spiegel"):
        super().__init__(aperture, name)




class CoordinateBreak(Surface):
    """Koordinatenbruch wie Zemax (K7): verschiebt und kippt das lokale
    System, ohne optische Wirkung, ohne Apertur und ohne Medienwechsel.

    ``decenter`` (dx, dy) in mm, ``tilt`` (ax, ay, az) in Grad, ``order``
    0: erst dezentrieren, dann um x, y, z kippen; 1: um z, y, x kippen,
    dann dezentrieren. Rechnet nur im Kern (``moptics.kern``).
    """

    kind = KIND_COORD_BREAK

    def __init__(self, decenter=(0.0, 0.0), tilt=(0.0, 0.0, 0.0),
                 order: int = 0, name: str = "Koordinatenbruch"):
        super().__init__(None, name)
        self.decenter = tuple(float(v) for v in decenter)
        self.tilt = tuple(float(v) for v in tilt)
        if len(self.decenter) != 2 or len(self.tilt) != 3:
            raise ValueError("decenter braucht 2, tilt 3 Werte.")
        if order not in (0, 1):
            raise ValueError("order muss 0 oder 1 sein.")
        self.order = int(order)

    def __repr__(self) -> str:
        return (f"CoordinateBreak({self.name!r}, decenter={self.decenter}, "
                f"tilt={self.tilt}, order={self.order})")


class ConicMirror(Surface):
    """Spiegel als Kegelschnitt (Matlab ConicMirror); r = inf → Planspiegel."""

    kind = KIND_CONIC_MIRROR
    reflective = True

    def __init__(self, radius: float, conic: float = 0.0, aperture=None,
                 name: str = "Spiegel"):
        super().__init__(aperture, name)
        self.radius = math.inf if radius is None else float(radius)
        self.conic = float(conic)
        if not math.isfinite(self.radius):
            self.kind = KIND_MIRROR



    def sag(self, r):
        return conic_sag(self.radius, self.conic, r)




class ThinLens(Surface):
    """Ideale dünne Linse mit Brennweite f (f < 0: Zerstreuungslinse)."""

    kind = KIND_THIN_LENS
    refractive = True

    def __init__(self, focal_length: float, aperture=None, name: str = "Linse"):
        super().__init__(aperture, name)
        self.focal_length = float(focal_length)



    def __repr__(self) -> str:
        ap = "" if self.aperture is None else f", {self.aperture}"
        return f"ThinLens({self.name!r}, f={self.focal_length}{ap})"


class DiffractionGrating(Surface):
    """Strichgitter wie Zemax „Diffraction Grating“ (K9a).

    Grundfläche eben, Kugel oder Konik (``radius``, ``conic``); Linien
    parallel zur lokalen x-Achse, ``lines_per_um`` T in Linien pro µm
    (unabhängig von der Längeneinheit), ``order`` M. Gittergleichung an
    der ebenen Fläche: n₂ sin θ₂ − n₁ sin θ₁ = M λ T, M > 0 lenkt nach +y.
    Andere Strichrichtung über Koordinatenbrüche. Rechnet nur im Kern.
    """

    kind = KIND_GRATING
    refractive = True

    def __init__(self, lines_per_um: float, order: float = 1.0,
                 radius: float = math.inf, conic: float = 0.0,
                 aperture=None, name: str = "Gitter"):
        super().__init__(aperture, name)
        self.radius = math.inf if radius is None else float(radius)
        self.conic = float(conic)
        self.lines_per_um = float(lines_per_um)
        self.order = float(order)
        if not (math.isfinite(self.lines_per_um)
                and math.isfinite(self.order)):
            raise ValueError("lines_per_um und order müssen endlich sein.")

    @property
    def params(self) -> tuple:
        return (self.lines_per_um, self.order) + (0.0,) * 6



    def sag(self, r):
        if not math.isfinite(self.radius):
            return np.zeros_like(np.asarray(r, dtype=float))
        return conic_sag(self.radius, self.conic, r)

    def __repr__(self) -> str:
        return (f"{type(self).__name__}({self.name!r}, "
                f"T={self.lines_per_um}/µm, M={self.order}, "
                f"r={self.radius})")


class ReflectiveGrating(DiffractionGrating):
    """Reflexionsgitter (Zemax: Gitter mit Medium MIRROR), sonst wie
    :class:`DiffractionGrating`."""

    kind = KIND_GRATING_MIRROR
    refractive = False
    reflective = True

    def __init__(self, lines_per_um: float, order: float = 1.0,
                 radius: float = math.inf, conic: float = 0.0,
                 aperture=None, name: str = "Reflexionsgitter"):
        super().__init__(lines_per_um, order, radius, conic, aperture, name)


class AbcdSurface(Surface):
    """ABCD-Fläche wie Zemax „ABCD“ (K9a): Black Box in der Ebene z = 0.

    Je Richtung (x′, ω′) = [[A, B], [C, D]] (x, ω), ω = Steigung gegen die
    Laufrichtung (wie die dünne Linse: d_x/|d_z|); ``x`` = (Ax, Bx, Cx, Dx),
    ``y`` = (Ay, By, Cy, Dy), ohne ``y`` wie x. Eine dünne Linse ist
    (1, 0, −1/f, 1). Die Brechzahl geht nicht ein: Ein Medienwechsel
    gehört in D (det = n₁/n₂). In der Schreibweise der Vorlesung
    (DIN 1335, (h, σ) mit σ = −u) wird B → −B, C → −C. Keine OPD-
    Auswertung (Phase unbekannt). Rechnet nur im Kern.
    """

    kind = KIND_ABCD

    def __init__(self, x, y=None, aperture=None, name: str = "ABCD"):
        super().__init__(aperture, name)
        self.x = tuple(float(v) for v in x)
        self.y = self.x if y is None else tuple(float(v) for v in y)
        if len(self.x) != 4 or len(self.y) != 4:
            raise ValueError("x und y brauchen je 4 Werte (A, B, C, D).")
        if not all(math.isfinite(v) for v in self.x + self.y):
            raise ValueError("ABCD-Werte müssen endlich sein.")

    @property
    def params(self) -> tuple:
        return self.x + self.y



    def __repr__(self) -> str:
        return f"AbcdSurface({self.name!r}, x={self.x}, y={self.y})"
