"""Szene für die 3D-Ansicht (Zemax „3D Layout“ und „Shaded Model“), ohne Qt
und ohne VTK.

Liefert reine numpy-Daten, die :mod:`moptics.gui.views3d` mit PyVista
zeichnet:

* :class:`Surface3D` je Fläche: Koordinatensystem (Scheitel ``o``, Achsen
  ``R`` als Spalten, global = o + R·lokal), Apertur als
  :class:`~moptics.design.aperture.SurfaceAperture` (Kreis, Ring,
  Rechteck, Ellipse, dezentriert; ohne Flächenapertur ein Kreis mit dem
  Halbdurchmesser) und eine Pfeilhöhe ``sag(x, y)``. Gezeichnet wird über
  ein Gitter von der Aperturmitte zum Aperturrand, das
  :func:`surface_grid` in globale Koordinaten bringt. Asphären und Toroide
  brauchen nur eine andere ``sag``-Funktion.
* :class:`Body3D` je Linse: Vorder- und Rückfläche. Zwei koaxiale Kreise
  verbindet eine ebene Ringfläche (kleinere Fläche bis zum größeren
  Radius) und ein Zylinder; sonst werden die Ränder Punkt für Punkt über
  die Aperturkontur verbunden (gekippte ebene Flächen mit
  Rechteckapertur ergeben so einen Polyeder, z. B. ein Prisma). Liefe der
  Rand dabei rückwärts (Ränder kreuzen sich), entfällt er, und nur die
  Flächen werden gezeichnet. Spiegel bekommen einen Träger.
* :class:`RayBundle3D` je Feld und Wellenlänge: Strahlpolygone.

Lage der Flächen: :func:`surface_frames` (heute
:func:`moptics.design.geometry.frames`, später ``kern.global_vertices``).
Strahlen: :class:`RaySource` kapselt den Weg zu den Strahldaten; heute
der Strahlstart der Analysen (Kern K3 oder numpy-Tracer), später der Kern
mit K7, ohne dass sich die Szene ändert.

Koordinaten wie Zemax: global = System von OBJ, +z nach rechts, +y oben.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from . import geometry
from .aperture import SurfaceAperture, circle
from .i18n import Msg, kern_message

PATTERNS = ("xy", "y", "x", "ring", "grid")
COLOR_BY = ("field", "wave")
SECTIONS = {"full": 1.0, "3/4": 0.75, "1/2": 0.5}


# ---------------------------------------------------------------------------
# Einstellungen und Ergebnis
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Scene3DSettings:
    """Einstellungen wie Zemax „3D Layout“/„Shaded Model“.

    ``first``/``last``: erste und letzte gezeichnete Fläche (``last`` < 0:
    Bildfläche). ``field``/``wave``: Index oder ``None`` für alle.
    ``n_rays``: Strahlen je Feld und Wellenlänge (Fächer), Punkte auf dem
    Ring bzw. Gitterpunkte je Richtung. ``pattern``: ``"xy"``, ``"y"``,
    ``"x"``, ``"ring"``, ``"grid"``. ``section``: ``"full"``, ``"3/4"``,
    ``"1/2"`` (Zemax Draw Section)."""

    first: int = 1
    last: int = -1
    field: int | None = None
    wave: int | None = None
    n_rays: int = 7
    pattern: str = "y"
    delete_vignetted: bool = False
    section: str = "full"
    n_rho: int = 12               # radiale Stützstellen (Radial Segments)
    n_phi: int = 48               # Umfang (Angular Segments)


@dataclass
class Surface3D:
    index: int
    label: str
    o: np.ndarray                 # Scheitel global
    R: np.ndarray                 # Spalten: lokale x̂, ŷ, ẑ global
    sag: Callable                 # z_lokal = sag(x, y)
    center: tuple                 # Mitte der Apertur (x, y) lokal
    radius: float                 # größte halbe Ausdehnung um die Mitte
    mirror: bool = False
    glass_after: bool = False
    is_stop: bool = False
    is_image: bool = False
    is_object: bool = False
    paraxial: bool = False
    direction_in: int = 1         # Laufrichtung des Lichts vor der Fläche
    aperture: SurfaceAperture | None = None   # None: Kreis center/radius
    kind: str = "STANDARD"        # Flächenart (GRATING, ABCD: kenntlich)

    @property
    def shape(self) -> SurfaceAperture:
        if self.aperture is not None:
            return self.aperture
        return circle(self.radius, decenter_x=self.center[0],
                      decenter_y=self.center[1])

    def to_global(self, loc: np.ndarray) -> np.ndarray:
        return self.o + loc @ self.R.T


@dataclass
class Body3D:
    """Linse aus ``front`` und ``back`` (Indizes in ``Scene3D.surfaces``)
    oder Spiegelträger (``back`` = None, Dicke ``substrate``)."""

    front: int
    back: int | None
    substrate: float = 0.0


@dataclass
class RayBundle3D:
    field_index: int
    wave_index: int
    paths: list                   # je Strahl (n, 3) global


@dataclass
class Scene3D:
    title: str
    surfaces: list
    bodies: list
    rays: list
    fields: tuple
    wavelengths: tuple
    infinite: bool
    settings: Scene3DSettings
    issues: list = field(default_factory=list)

    def bounds(self) -> tuple:
        pts = [s.o for s in self.surfaces]
        for b in self.rays:
            pts.extend(p for path in b.paths for p in path)
        a = np.array(pts) if pts else np.zeros((1, 3))
        return a.min(axis=0), a.max(axis=0)


# ---------------------------------------------------------------------------
# Geometrie
# ---------------------------------------------------------------------------
def surface_frames(model):
    """Koordinatensysteme aller Zeilen im System von OBJ.

    Einziger Ort, an dem die Szene die Lage der Flächen holt: später
    ``kern.global_vertices`` (gleiche Konvention: o, R, direction)."""
    return geometry.frames(model.doc_rows, model.resolved,
                           model.doc_system.object_reference, reference=0)


def _sag_function(surf, paraxial: bool) -> Callable:
    if paraxial:
        return lambda x, y: np.zeros_like(np.asarray(x, dtype=float))
    fn = getattr(surf, "sag_grid", None)
    if fn is None:
        return lambda x, y: np.nan_to_num(np.asarray(
            surf.sag(np.hypot(x, y)), dtype=float))
    return lambda x, y: np.nan_to_num(np.asarray(fn(x, y), dtype=float))


def _aperture_from_shape(shape, f) -> tuple:
    """Mitte und Radius der gezeichneten Apertur aus dem 2D-Layout (dort
    ist auch der genutzte Bereich außermittiger Spiegel bestimmt)."""
    if shape.yz is None or shape.xz is None:
        return (0.0, 0.0), float(shape.sd)
    ly = (shape.yz - f.o) @ f.R
    lx = (shape.xz - f.o) @ f.R
    y0, y1 = float(ly[0, 1]), float(ly[-1, 1])
    x0, x1 = float(lx[0, 0]), float(lx[-1, 0])
    cy, cx = 0.5 * (y0 + y1), 0.5 * (x0 + x1)
    hy, hx = 0.5 * abs(y1 - y0), 0.5 * abs(x1 - x0)
    big = max(hx, hy, 1e-3)
    cx = 0.0 if abs(cx) < 1e-9 * big else cx
    cy = 0.0 if abs(cy) < 1e-9 * big else cy
    # Außermittig genutzte Zone (Off-axis-Spiegel): Kreis mit der Breite
    # in Richtung der Verschiebung; quer dazu reicht das 2D-Layout bis zur
    # Achse und wäre zu groß.
    if cy != 0.0 and cx == 0.0:
        rad = hy
    elif cx != 0.0 and cy == 0.0:
        rad = hx
    else:
        rad = big
    return (cx, cy), max(rad, 1e-3)


def _u(n_phi: int, section: str) -> np.ndarray:
    """Randparameter u (Bruchteil des Umfangs, u = 0 bei +x), n_phi + 1
    Werte; n_phi wird auf ein Vielfaches von 8 gerundet, damit die Ecken
    einer Rechteckapertur genau getroffen werden."""
    n_phi = max(8, 8 * int(round(n_phi / 8)))
    frac = SECTIONS.get(section, 1.0)
    if frac >= 1.0:
        return np.linspace(0.0, 1.0, n_phi + 1)
    # Weggeschnitten wird die Seite zum Betrachter (−x) bzw. das Viertel
    # −x, −y; so sieht man von der Standardansicht ins Innere.
    n = max(int(round(n_phi * frac)), 4)
    return np.linspace(-0.25, -0.25 + frac, n + 1)


def surface_grid(s: Surface3D, n_rho: int = 12, n_phi: int = 48,
                 section: str = "full", radius: float | None = None,
                 z_const: float | None = None) -> np.ndarray:
    """Gitter einer Fläche global, Form (n_rho, n_phi + 1, 3): von der
    Aperturmitte (beim Ring vom Innenrand) zum Aperturrand.

    ``radius``: Kreis mit diesem Radius statt der Apertur (ebene Ringfläche
    am Linsenrand); ``z_const``: lokales z fest statt der Pfeilhöhe."""
    ap = s.shape
    u = _u(n_phi, section)
    if radius is None:
        outer = ap.outline(u)
        inner = (ap.outline(u, inner=True) if ap.is_ring
                 else np.repeat(np.array([ap.center]), len(u), axis=0))
    else:
        outer = circle(radius, decenter_x=ap.center[0],
                       decenter_y=ap.center[1]).outline(u)
        inner = ap.outline(u)
    f = np.linspace(0.0, 1.0, max(int(n_rho), 2))[:, None, None]
    xy = inner[None] + f * (outer - inner)[None]
    lx, ly = xy[..., 0], xy[..., 1]
    if z_const is None:
        lz = s.sag(lx.ravel(), ly.ravel()).reshape(lx.shape)
    else:
        lz = np.full_like(lx, z_const)
    loc = np.stack([lx, ly, lz], axis=-1)
    return s.to_global(loc)


def rim(s: Surface3D, n_phi: int = 48, section: str = "full",
        radius: float | None = None, z_const: float | None = None
        ) -> np.ndarray:
    """Randkurve (n_phi + 1, 3) global."""
    return surface_grid(s, 2, n_phi, section, radius, z_const=z_const)[-1]


def grating_lines(s: Surface3D, n: int = 15, n_pts: int = 25) -> list:
    """Striche eines Gitters zum Zeichnen: ``n`` Linien parallel zur
    lokalen x-Achse (Strichrichtung) über die Apertur, je (m, 3) global,
    leicht vor der Fläche (gegen das einfallende Licht)."""
    ap = s.shape
    y0, y1 = ap.extent_y()
    x0, x1 = ap.extent_x()
    out = []
    lift = -0.002 * max(s.radius, 1e-3) * s.direction_in
    for y in np.linspace(y0, y1, n + 2)[1:-1]:
        x = np.linspace(x0, x1, n_pts)
        yy = np.full_like(x, y)
        inside = ap.contains(x, yy)
        if inside.sum() < 2:
            continue
        x, yy = x[inside], yy[inside]
        z = np.asarray(s.sag(x, yy), dtype=float) + lift
        out.append(s.to_global(np.column_stack([x, yy, z])))
    return out


def rim_sag(s: Surface3D) -> float:
    """Mittlere Pfeilhöhe am Rand (für die ebene Ringfläche)."""
    xy = s.shape.outline(np.linspace(0, 1, 33)[:-1])
    return float(np.mean(s.sag(xy[:, 0], xy[:, 1])))


def _coaxial_circles(f: Surface3D, k: Surface3D) -> bool:
    """Zwei Kreisaperturen (kein Ring) um dieselbe Achse."""
    a, b = f.shape, k.shape
    if a.kind != "CIRCULAR" or b.kind != "CIRCULAR" or a.is_ring \
            or b.is_ring:
        return False
    if not np.allclose(f.R[:, 2] @ k.R[:, 2], 1.0, atol=1e-9) and \
            not np.allclose(f.R[:, 2] @ k.R[:, 2], -1.0, atol=1e-9):
        return False
    ca = f.to_global(np.array([*a.center, 0.0]))
    cb = k.to_global(np.array([*b.center, 0.0]))
    d = cb - ca
    off = d - (d @ f.R[:, 2]) * f.R[:, 2]
    return float(np.linalg.norm(off)) <= 1e-9 * max(a.r_max, b.r_max, 1.0)


def side_ok(f: Surface3D, k: Surface3D, rim_a: np.ndarray,
            rim_b: np.ndarray) -> bool:
    """Lässt sich der Rand Punkt für Punkt von ``rim_a`` (Fläche ``f``)
    nach ``rim_b`` (Fläche ``k``) ziehen, ohne dass sich Ränder und
    Flächen kreuzen? Jeder Randpunkt von ``k`` muss in Lichtrichtung hinter
    (oder auf) der Fläche ``f`` liegen und jeder Randpunkt von ``f`` vor
    (oder auf) ``k``; zusammenfallende Kanten wie beim Prisma sind
    erlaubt."""
    size = float(np.ptp(np.vstack([rim_a, rim_b]), axis=0).max())
    tol = 1e-6 * max(size, 1.0)
    d = k.direction_in

    def height(s: Surface3D, pts: np.ndarray) -> np.ndarray:
        loc = (pts - s.o) @ s.R
        return (loc[:, 2] - s.sag(loc[:, 0], loc[:, 1])) * d

    return bool(np.all(height(f, rim_b) >= -tol)
                and np.all(height(k, rim_a) <= tol))


def body_parts(scene: Scene3D, b: Body3D, n_rho: int | None = None,
               n_phi: int | None = None) -> list:
    """Netze eines Körpers als Liste strukturierter Gitter (n, m, 3):
    Ringflächen und Rand (beim Spiegel auch die Rückseite). Die Flächen
    selbst zeichnet der Aufrufer."""
    s0 = scene.settings
    st = Scene3DSettings(n_rho=n_rho or s0.n_rho, n_phi=n_phi or s0.n_phi,
                         section=s0.section)
    f = scene.surfaces[b.front]
    out = []
    if b.back is None:                                   # Spiegelträger
        t = b.substrate * f.direction_in
        z_rim = rim_sag(f)
        back = Surface3D(f.index, f.label, f.o, f.R,
                         lambda x, y, s=f.sag, t=t: s(x, y) + t,
                         f.center, f.radius, aperture=f.aperture)
        out.append(surface_grid(back, st.n_rho, st.n_phi, st.section))
        a = rim(f, st.n_phi, st.section)
        c = rim(f, st.n_phi, st.section, z_const=z_rim + t)
        out.append(np.stack([a, c]))
        return out
    k = scene.surfaces[b.back]
    if _coaxial_circles(f, k):
        rmax = max(f.shape.r_max, k.shape.r_max)
        outer = []
        for s in (f, k):
            a = rim(s, st.n_phi, st.section)
            if s.shape.r_max < rmax * (1 - 1e-9):
                zr = rim_sag(s)
                c = rim(s, st.n_phi, st.section, radius=rmax, z_const=zr)
                out.append(np.stack([a, c]))             # ebene Ringfläche
                outer.append(c)
            else:
                outer.append(a)
        out.append(np.stack(outer))                      # Rand
        return out
    # Allgemein: Ränder Punkt für Punkt über die Aperturkontur verbinden
    a = rim(f, st.n_phi, st.section)
    c = rim(k, st.n_phi, st.section)
    if side_ok(f, k, a, c):
        out.append(np.stack([a, c]))
    return out


# ---------------------------------------------------------------------------
# Strahlen
# ---------------------------------------------------------------------------
def pupil_pattern(pattern: str, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Normierte Pupillenkoordinaten (px, py) nach Zemax „Ray Pattern“."""
    n = max(int(n), 1)
    lin = np.linspace(-1.0, 1.0, n) if n > 1 else np.zeros(1)
    if pattern == "y":
        return np.zeros_like(lin), lin
    if pattern == "x":
        return lin, np.zeros_like(lin)
    if pattern == "xy":
        px = np.concatenate([np.zeros_like(lin), lin])
        py = np.concatenate([lin, np.zeros_like(lin)])
        return px, py
    if pattern == "ring":
        a = 2 * np.pi * np.arange(n) / n
        return np.sin(a), np.cos(a)
    if pattern == "grid":
        gx, gy = np.meshgrid(lin, lin)
        keep = gx ** 2 + gy ** 2 <= 1.0 + 1e-12
        return gx[keep], gy[keep]
    raise ValueError(Msg("scene3d.unknown_pattern", pattern=pattern))


class RaySource:
    """Strahldaten für die Szene.

    ``paths(i_field, i_wave, px, py)`` → (Punkte (n_surf, N, 3) global,
    letzte gültige Fläche (N,), Bild erreicht (N,)). Heute über den
    Strahlstart der Analysen (Kern K3 oder numpy); ein Kern mit K7 setzt
    hier ein, ohne dass sich die Szene ändert."""

    def __init__(self, result):
        from .analyses import _Launcher
        self.model = result.model
        self.launcher = _Launcher(result.model, result.engine == "kern")

    @property
    def fields(self) -> tuple:
        return tuple(self.launcher.fields)

    def paths(self, i_field: int, i_wave: int, px, py):
        n_surf = len(self.model.system)
        p, d, ok0 = self.launcher.rays(i_field, px, py, i_wave)
        res = self.launcher.trace(p, d, i_wave, history=True)
        h = np.array(res.history, dtype=float)          # (n_surf, N, 3)
        last = np.where(res.alive, n_surf - 1,
                        np.maximum(res.stopped_at - 1, 0)).astype(int)
        return h, last, np.asarray(res.alive & ok0, dtype=bool)


def _ray_paths(source: RaySource, k: int, w: int, st: Scene3DSettings,
               first: int, last_s: int) -> list:
    px, py = pupil_pattern(st.pattern, st.n_rays)
    from .document import max_rays
    lim = max_rays()                  # Demo: Grenze des Kerns
    n = st.n_rays
    while lim is not None and len(px) > lim and n > 1:
        n -= 1
        px, py = pupil_pattern(st.pattern, n)
    h, last, ok = source.paths(k, w, px, py)
    out = []
    for j in range(h.shape[1]):
        if st.delete_vignetted and not ok[j]:
            continue
        stop = min(int(last[j]), last_s)
        if stop <= first:
            continue
        pts = h[first:stop + 1, j]
        pts = pts[np.all(np.isfinite(pts), axis=1)]
        if len(pts) >= 2:
            out.append(pts)
    return out


# ---------------------------------------------------------------------------
# Szene
# ---------------------------------------------------------------------------
def build_scene(result, settings: Scene3DSettings | None = None,
                source: RaySource | None = None) -> Scene3D:
    """Szene aus einem :class:`~moptics.design.analyses.AnalysisResult`."""
    st = settings or Scene3DSettings()
    model = result.model
    lay = result.layout
    if model is None or not model.ok or lay is None:
        raise ValueError(Msg("scene3d.no_model"))
    n = len(model.system)
    first = min(max(int(st.first), 0), n - 1)
    last = n - 1 if st.last < 0 else min(int(st.last), n - 1)
    if last < first:
        first, last = last, first
    fr = surface_frames(model)
    rows = model.doc_rows
    surfaces: list[Surface3D] = []
    index_of = {}
    for i in range(first, last + 1):
        shape = lay.surfaces[i]
        if shape.coordbrk:
            continue
        if i == 0 and model.infinite:
            continue                    # Objekt im Unendlichen
        f = fr[i]
        ap = getattr(rows[i], "aperture", None)
        if ap is not None:
            center = ap.center
            hx, hy = ap.half_widths()
            rad = max(hx, hy)
        else:
            center, rad = _aperture_from_shape(shape, f)
        surf = model.system.entries[i].surface
        d_in = fr[i - 1].direction if i > 0 else 1
        index_of[i] = len(surfaces)
        surfaces.append(Surface3D(
            i, shape.label, f.o.copy(), f.R.copy(),
            _sag_function(surf, shape.paraxial), center, rad,
            mirror=bool(rows[i].is_mirror), glass_after=shape.glass_after,
            is_stop=shape.is_stop, is_image=(i == n - 1),
            is_object=(i == 0), paraxial=shape.paraxial, direction_in=d_in,
            aperture=ap, kind=rows[i].kind))
    bodies = []
    for s in surfaces:
        if s.mirror:
            bodies.append(Body3D(index_of[s.index], None,
                                 substrate=max(0.12 * s.radius, 0.5)))
            continue
        if not s.glass_after or s.paraxial:
            continue
        j = s.index + 1                 # nächste echte Fläche (CB übergehen)
        while j <= last and lay.surfaces[j].coordbrk:
            j += 1
        if j in index_of:
            bodies.append(Body3D(index_of[s.index], index_of[j]))
    source = source or RaySource(result)
    fields = source.fields
    nw = len(model.wavelengths)
    f_sel = range(len(fields)) if st.field is None else [st.field]
    w_sel = range(nw) if st.wave is None else [st.wave]
    rays = []
    issues = []
    for k in f_sel:
        if not 0 <= k < len(fields):
            continue
        for w in w_sel:
            if not 0 <= w < nw:
                continue
            try:
                rays.append(RayBundle3D(k, w, _ray_paths(
                    source, k, w, st, first, last)))
            except Exception as e:  # noqa: BLE001 - Hinweis im Fenster
                issues.append(kern_message(e))
    title = getattr(model.system, "name", "") or ""
    return Scene3D(title, surfaces, bodies, rays, tuple(fields),
                   tuple(model.wavelengths), bool(model.infinite), st, issues)


def n_surfaces(result) -> int:
    return len(result.model.system) if result and result.model.ok else 0


__all__ = ["Body3D", "COLOR_BY", "PATTERNS", "RayBundle3D", "RaySource",
           "SECTIONS", "Scene3D", "Scene3DSettings", "Surface3D",
           "body_parts", "build_scene", "pupil_pattern", "rim", "rim_sag",
           "side_ok",
           "surface_frames", "surface_grid"]

