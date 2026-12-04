"""Analysen für die Oberfläche: Layout, Spotdiagramm, Ray Fan (ohne Qt).

Jede Analyse ist eine Funktion ``(DesignModel, Einstellungen) -> Ergebnis``
und liefert nur Zahlen (numpy-Arrays, Datenklassen). Gezeichnet wird
woanders (:mod:`moptics.gui.views`), im GUI-Thread.

Gerechnet wird im Rust-Kern über :mod:`moptics.kern` (K3: Felder,
Strahlzielung, Spot, Ray Fan). Fehlt der Kern oder ist er älter als K3,
rechnet dieselbe Funktion mit numpy: Start über die paraxiale
Eintrittspupille ohne Strahlzielung, Durchrechnung mit
:func:`moptics.kern.trace` (numpy-Fallback).

:func:`compute` baut aus einem Dokument das Modell und alle Analysen in
einem Aufruf; das ist der Rechenauftrag des Arbeitsthreads.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

from .. import _profil, kern
from ..materials import AIR
from ..surfaces import ThinLens
from . import geometry
from .build import DesignModel, build
from .document import LensDocument, max_rays
from .i18n import Msg, kern_message
from .solve import Issue

# ---------------------------------------------------------------------------
# Ergebnisse
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RayPaths:
    """Strahlen eines Felds, globale Koordinaten (System von OBJ): ``z``,
    ``y``, ``x`` (n_surf, N), ``last`` (N,) letzte gültige Fläche, ``ok``
    (N,) Bild erreicht. Gezeichnet im Schnitt y-z bzw. x-z."""

    field_index: int
    z: np.ndarray
    y: np.ndarray
    last: np.ndarray
    ok: np.ndarray
    x: np.ndarray | None = None


@dataclass(frozen=True)
class SurfaceShape:
    """Profil einer Fläche im Schnitt: ``z``, ``y`` (Punkte), Halbdurchmesser
    ``sd`` (automatisch oder vom Nutzer), ``glass_after``."""

    index: int
    label: str
    z0: float
    z: np.ndarray
    y: np.ndarray
    sd: float
    sd_auto: bool
    is_stop: bool
    glass_after: bool
    paraxial: bool
    # Globale Lage (System von OBJ): Profil im lokalen y-z-Schnitt als
    # (x, y, z) in ``yz``, im lokalen x-z-Schnitt in ``xz`` (je (41, 3));
    # Scheitel ``origin``, Normale ``axis``. CB: nichts zu zeichnen.
    yz: np.ndarray | None = None
    xz: np.ndarray | None = None
    origin: np.ndarray | None = None
    axis: np.ndarray | None = None
    mirror: bool = False
    coordbrk: bool = False
    mesh: np.ndarray | None = None      # (n_r, n_phi, 3) global, für 3D
    kind: str = "STANDARD"              # Flächenart (Gitter, ABCD zeichnen)


@dataclass(frozen=True)
class LayoutResult:
    surfaces: list
    rays: list
    fields: tuple


@dataclass(frozen=True)
class FieldSpot:
    """Spot eines Felds. ``points[k]`` = (x, y) relativ zum Bezug für
    Wellenlänge k (mm bzw. mrad im afokalen Modus)."""

    field: float
    points: list
    rms: float
    geo: float
    n_ok: int
    n_total: int


@dataclass(frozen=True)
class SpotResult:
    fields: list
    wavelengths: tuple
    unit: str                    # "mm" oder "mrad"
    reference: str               # "Schwerpunkt"
    airy_radius: float           # gleiche Einheit wie die Punkte, nan afokal


@dataclass(frozen=True)
class FieldFan:
    """Ray Fan eines Felds: ``pupil`` (n,), je Wellenlänge ``ey`` (tangential
    e_y über P_y) und ``ex`` (sagittal e_x über P_x); nan = Strahl
    verloren."""

    field: float
    pupil: np.ndarray
    ey: list
    ex: list


@dataclass(frozen=True)
class FanResult:
    fields: list
    wavelengths: tuple
    unit: str


@dataclass(frozen=True)
class AnalysisResult:
    """Alles, was die Oberfläche für eine Revision anzeigt."""

    revision: int
    model: DesignModel
    layout: LayoutResult | None
    spot: SpotResult | None
    fan: FanResult | None
    engine: str                  # "kern" oder "numpy"
    seconds: float
    issues: list = field(default_factory=list)
    curves: object = None        # extras.FieldCurves (Verzeichnung, Farbquer)
    focal: object = None         # extras.FocalShift (Farblängsfehler)
    coeffs: object = None        # extras.Coefficients (Querabweichung)


# ---------------------------------------------------------------------------
# Einstellungen
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Settings:
    layout_rays: int = 7          # Strahlen je Feld
    spot_rings: int = 6
    fan_rays: int = 41
    engine: str = "auto"          # "auto", "kern", "numpy"
    extras: bool = True           # Verzeichnung, Farbfehler, Koeffizienten


def kern_k3() -> bool:
    """Ist der Kern gebaut und kennt er die Analysen von K3?"""
    return kern.available() and hasattr(kern._kern, "Setup")


_K7: bool | None = None


def kern_k7() -> bool:
    """Rechnet der Kern gekippte und dezentrierte Systeme (Schritt K7)?
    Einmal ausprobiert an einem kleinen Faltspiegel, dann gemerkt."""
    global _K7
    if _K7 is None:
        _K7 = False
        if kern_k3():
            try:
                from ..surfaces import ConicMirror, Plane
                from ..system import OpticalSystem
                s = OpticalSystem("Probe")
                s.add(Plane(None, "OBJ"), 10.0)
                s.add(ConicMirror(-200.0), -50.0, tilt=(5.0, 0.0, 0.0))
                s.add(Plane(None, "IMA"))
                cs = s.compile([0.5876])
                kern.paraxial(cs, ("epd", 10.0), infinite=True, field=0.0,
                              stop=1, wl_index=0)
                _K7 = True
            except Exception:  # noqa: BLE001 - Kern ohne K7
                _K7 = False
    return _K7


def use_kern_for(doc, engine: str = "auto") -> bool:
    """Kern verwenden? Gekippte Systeme rechnet bis K7 nur numpy. Die Demo
    hat keine numpy-Durchrechnung: dort immer der Kern."""
    if _profil.PROFIL == "demo":
        return True
    if engine == "numpy":
        return False
    if engine == "kern":
        return True
    if not kern_k3():
        return False
    from .solve import resolve
    return kern_k7() or not resolve(doc).tilted


# ---------------------------------------------------------------------------
# Strahlstart
# ---------------------------------------------------------------------------
class _Launcher:
    """Startstrahlen aus Feld (Index) und Pupillenkoordinaten.

    Kern (K3): normierte Koordinaten mit Strahlzielung nach den
    Systemdaten. numpy: paraxiale Eintrittspupille, keine Strahlzielung.
    """

    def __init__(self, model: DesignModel, use_kern: bool, fields=None):
        self.model = model
        doc_sd = model.doc_system
        own = fields is None
        self.fields = ([float(y) for y, _ in doc_sd.fields] if own
                       else [float(f) for f in fields])
        if _profil.PROFIL == "demo":
            use_kern = True               # Demo: nur der Kern
        self.use_kern = use_kern
        self.afocal = bool(doc_sd.afocal)
        if use_kern:
            cs = model.compiled
            self.ks = kern.to_kern(cs)
            ap = _kern_aperture(doc_sd, model.resolved)
            self.st = kern.setup(
                ap, model.infinite, [(0.0, f) for f in self.fields],
                wavelengths=list(range(len(model.wavelengths))),
                primary=model.primary,
                field_weights=([float(w) for _, w in doc_sd.fields] if own
                               else None),
                wl_weights=[float(w) for _, w in doc_sd.wavelengths],
                stop=model.stop,
                aiming="real" if doc_sd.ray_aiming == "CHIEF" else "off",
                afocal=self.afocal)
            info = kern.aim_info(self.ks, self.st)
            self.max_field = float(info.get("max_field", 0.0)) or max(
                (abs(f) for f in self.fields), default=0.0)
        else:
            c = model.characteristics
            if c is None:
                raise ValueError(Msg("analyses.no_characteristics"))
            self.z_ep = c.z_ep
            self.r_ep = 0.5 * c.d_ep * (1.0 - 1e-9)
            self.max_field = max((abs(f) for f in self.fields), default=0.0)

    def rays(self, i_field: int, px, py, wl: int):
        px = np.atleast_1d(np.asarray(px, dtype=float))
        py = np.atleast_1d(np.asarray(py, dtype=float))
        f = self.fields[i_field]
        if self.use_kern:
            hy = 0.0 if self.max_field == 0 else f / self.max_field
            n = len(px)
            p, d, ok = kern.launch(self.ks, self.st, np.zeros(n),
                                   np.full(n, hy), px, py, wl)
            return p, d, ok
        target = np.column_stack([px * self.r_ep, py * self.r_ep,
                                  np.full(len(px), self.z_ep)])
        if self.model.infinite:
            t = math.tan(math.radians(f))
            d = np.repeat(np.array([[0.0, t, 1.0]]), len(px), axis=0)
            p = target - d * self.z_ep
        else:
            p = np.repeat(np.array([[0.0, f, 0.0]]), len(px), axis=0)
            d = target - p
        d = d / np.linalg.norm(d, axis=1)[:, None]
        return p, d, np.ones(len(px), dtype=bool)

    def trace(self, p, d, wl: int, history: bool = False):
        cs = self.model.compiled
        kw = {"kern_system": self.ks} if self.use_kern else {}
        return kern.trace(cs, p, d, np.full(len(p), wl, dtype=np.int64),
                          keep_history=history,
                          engine="auto" if self.use_kern else "numpy", **kw)


def _kern_aperture(sd, resolved):
    from .build import kern_aperture
    return kern_aperture(sd, resolved)


def _image(res, afocal: bool):
    """Bildort (x, y) in mm oder Richtung in mrad; nan für verlorene."""
    if afocal:
        dz = res.d[:, 2]
        xy = np.column_stack([np.arctan2(res.d[:, 0], dz),
                              np.arctan2(res.d[:, 1], dz)]) * 1000.0
    else:
        xy = res.p[:, :2].copy()
    xy[~res.alive] = np.nan
    return xy


# ---------------------------------------------------------------------------
# Analysen
# ---------------------------------------------------------------------------
def layout(model: DesignModel, launcher: _Launcher,
           n_rays: int = 7) -> LayoutResult:
    """Strahlen je Feld (Hauptwellenlänge, P_y von −1 bis 1) und
    Flächenprofile; automatische Halbdurchmesser aus der Strahlhülle."""
    system = model.system
    n_surf = len(system)
    py = np.linspace(-1.0, 1.0, max(int(n_rays), 2))
    rays = []
    env = np.zeros(n_surf)
    for k in range(len(launcher.fields)):
        p, d, ok0 = launcher.rays(k, np.zeros_like(py), py, model.primary)
        res = launcher.trace(p, d, model.primary, history=True)
        h = res.history                      # (n_surf, N, 3)
        last = np.where(res.alive, n_surf - 1,
                        np.maximum(res.stopped_at - 1, 0)).astype(int)
        z = h[:, :, 2].copy()
        y = h[:, :, 1].copy()
        x = h[:, :, 0].copy()
        for j in range(len(py)):
            z[last[j] + 1:, j] = np.nan
            y[last[j] + 1:, j] = np.nan
            x[last[j] + 1:, j] = np.nan
        rays.append(RayPaths(k, z, y, last, res.alive & ok0, x))
    rows = model.doc_rows
    fr = geometry.frames(rows, model.resolved,
                         model.doc_system.object_reference, reference=0)
    # Hülle der Strahlen je Fläche im lokalen System (Abstand zur Achse)
    # und genutzter Bereich in x und y (für dezentrierte Flächen)
    lo = np.full((n_surf, 2), np.inf)
    hi = np.full((n_surf, 2), -np.inf)
    for rp in rays:
        for i in range(n_surf):
            g = np.column_stack([rp.x[i], rp.y[i], rp.z[i]])
            loc = (g - fr[i].o) @ fr[i].R
            fin = np.all(np.isfinite(loc), axis=1)
            if not fin.any():
                continue
            loc = loc[fin]
            env[i] = max(env[i], float(np.hypot(loc[:, 0], loc[:, 1]).max()))
            lo[i] = np.minimum(lo[i], loc[:, :2].min(axis=0))
            hi[i] = np.maximum(hi[i], loc[:, :2].max(axis=0))
    margin = model.doc_system.sd_margin
    zs = np.array([f.o[2] for f in fr])
    shapes = []
    for i, e in enumerate(system.entries):
        user = rows[i].semi_diameter
        sd = user if user is not None else env[i] + margin
        if i in (0, n_surf - 1):
            sd = max(sd, 1e-3)
        sd = max(sd, 1e-3)
        surf = e.surface
        r = np.linspace(-sd, sd, 41)
        rx = r
        # Auto-Halbdurchmesser, Bündel trifft die Fläche neben dem Scheitel
        # (Off-axis-Spiegel): nur den genutzten Bereich zeichnen
        if user is None and 0 < i < n_surf - 1 and np.isfinite(lo[i, 1]):
            pad = margin + 0.02 * max(hi[i, 1] - lo[i, 1], 1e-3)
            if lo[i, 1] > 0 or hi[i, 1] < 0:
                r = np.linspace(lo[i, 1] - pad, hi[i, 1] + pad, 41)
            if lo[i, 0] > 0 or hi[i, 0] < 0:
                rx = np.linspace(lo[i, 0] - pad, hi[i, 0] + pad, 41)
        # Flächenapertur: gezeichnet wird genau ihr Bereich (Schnitt y-z
        # bzw. x-z durch die Aperturmitte)
        ap = getattr(rows[i], "aperture", None)
        if ap is not None and rows[i].kind != "COORDBRK":
            r = np.linspace(*ap.extent_y(), 41)
            rx = np.linspace(*ap.extent_x(), 41)
        paraxial = surf.kind == getattr(surf, "kind", None) and \
            type(surf).__name__ == "ThinLens"
        if paraxial:
            sag = np.zeros_like(r)
            sag_x = sag
        else:
            sag = np.nan_to_num(np.asarray(surf.sag(np.abs(r)), dtype=float))
            sag_x = np.nan_to_num(np.asarray(surf.sag(np.abs(rx)),
                                             dtype=float))
        glass = (i < n_surf - 1 and e.material is not AIR
                 and not rows[i].is_mirror)
        f = fr[i]
        mesh = None
        if rows[i].kind != "COORDBRK":
            cx = 0.5 * (r[0] + r[-1]) if r is not None else 0.0
            cxx = 0.5 * (rx[0] + rx[-1])
            rad = max(0.5 * (r[-1] - r[0]), 0.5 * (rx[-1] - rx[0]))
            rho = np.linspace(0.0, rad, 9)[:, None]
            phi = np.linspace(0.0, 2 * np.pi, 37)[None, :]
            lx = cxx + rho * np.cos(phi)
            ly = cx + rho * np.sin(phi)
            if paraxial:
                lz = np.zeros_like(lx)
            else:
                lz = np.nan_to_num(np.asarray(
                    surf.sag(np.hypot(lx, ly).ravel()),
                    dtype=float)).reshape(lx.shape)
            loc = np.stack([lx, ly, lz], axis=-1)
            mesh = f.o + loc @ f.R.T
        zero = np.zeros_like(r)
        yz = f.o + np.column_stack([zero, r, sag]) @ f.R.T
        xz = f.o + np.column_stack([rx, zero, sag_x]) @ f.R.T
        shapes.append(SurfaceShape(
            i, model.labels[i], float(zs[i]), yz[:, 2], yz[:, 1], float(sd),
            user is None, bool(rows[i].is_stop), bool(glass), paraxial,
            yz, xz, f.o.copy(), f.R[:, 2].copy(), bool(rows[i].is_mirror),
            rows[i].kind == "COORDBRK", mesh, kind=rows[i].kind))
    fields = tuple(launcher.fields)
    return LayoutResult(shapes, rays, fields)


def _hexapolar(n: int):
    px, py = [0.0], [0.0]
    for k in range(1, n + 1):
        m = 6 * k
        a = 2 * np.pi * np.arange(m) / m
        px.extend(k / n * np.sin(a))
        py.extend(k / n * np.cos(a))
    return np.array(px), np.array(py)


def spot(model: DesignModel, launcher: _Launcher, rings: int = 6) -> SpotResult:
    """Spotdiagramm je Feld, alle Wellenlängen, Bezug: gemeinsamer
    Schwerpunkt; RMS und GEO zum selben Bezug."""
    wls = model.wavelengths
    unit = "mrad" if launcher.afocal else "mm"
    out = []
    if launcher.use_kern:
        data = kern.spot(launcher.ks, launcher.st, "hexapolar",
                         capped_rings(rings))
        for k, f in enumerate(data):
            cx, cy = f["centroid"]
            pts = []
            for w in f["wls"]:
                x = np.where(w["ok"], w["x"] - cx, np.nan)
                y = np.where(w["ok"], w["y"] - cy, np.nan)
                pts.append((x, y))
            out.append(FieldSpot(launcher.fields[k], pts,
                                 float(f["rms_centroid"]),
                                 float(f["geo_centroid"]), int(f["n_ok"]),
                                 int(f["n_total"])))
    else:
        px, py = _hexapolar(int(rings))
        for k in range(len(launcher.fields)):
            raw = []
            for w in range(len(wls)):
                p, d, _ = launcher.rays(k, px, py, w)
                raw.append(_image(launcher.trace(p, d, w), launcher.afocal))
            allp = np.vstack(raw)
            good = np.isfinite(allp[:, 0])
            if good.any():
                c = allp[good].mean(axis=0)
                r2 = ((allp[good] - c) ** 2).sum(axis=1)
                rms, geo = float(np.sqrt(r2.mean())), float(np.sqrt(r2.max()))
            else:
                c, rms, geo = np.zeros(2), math.nan, math.nan
            pts = [(a[:, 0] - c[0], a[:, 1] - c[1]) for a in raw]
            out.append(FieldSpot(launcher.fields[k], pts, rms, geo,
                                 int(good.sum()), len(allp)))
    airy = math.nan
    ch = model.characteristics
    if ch is not None and not launcher.afocal:
        fw = ch.working_f_number
        if not math.isfinite(fw):
            fw = ch.f_number
        if math.isfinite(fw):
            airy = 1.22 * wls[model.primary] * 1e-3 * abs(fw)
    return SpotResult(out, tuple(wls), unit,
                      Msg("analyses.reference_centroid"), airy)


def capped_rings(rings: int) -> int:
    """Ringzahl der hexapolaren Abtastung, in der Demo so verkleinert, dass
    1 + 3 r (r + 1) Strahlen die Grenze des Kerns nicht überschreiten."""
    lim = max_rays()
    r = int(rings)
    while lim is not None and r > 1 and 1 + 3 * r * (r + 1) > lim:
        r -= 1
    return r


def capped_fan(n: int) -> int:
    """Strahlen je Fächerrichtung; in der Demo höchstens die Hälfte der
    Grenze (tangential und sagittal)."""
    lim = max_rays()
    return int(n) if lim is None else max(1, min(int(n), lim // 2))


def ray_fan(model: DesignModel, launcher: _Launcher, n: int = 41) -> FanResult:
    """Ray Fans je Feld gegen den Hauptstrahl der Hauptwellenlänge."""
    wls = model.wavelengths
    unit = "mrad" if launcher.afocal else "mm"
    out = []
    if launcher.use_kern:
        data = kern.ray_fan(launcher.ks, launcher.st, capped_fan(n))
        for k, f in enumerate(data):
            out.append(FieldFan(launcher.fields[k], np.asarray(f["pupil"]),
                                [np.asarray(w["tan_ey"]) for w in f["wls"]],
                                [np.asarray(w["sag_ex"]) for w in f["wls"]]))
        return FanResult(out, tuple(wls), unit)
    pup = np.linspace(-1.0, 1.0, int(n))
    zero = np.zeros_like(pup)
    for k in range(len(launcher.fields)):
        p, d, _ = launcher.rays(k, [0.0], [0.0], model.primary)
        ref = _image(launcher.trace(p, d, model.primary), launcher.afocal)[0]
        eys, exs = [], []
        for w in range(len(wls)):
            p, d, _ = launcher.rays(k, zero, pup, w)
            t = _image(launcher.trace(p, d, w), launcher.afocal)
            p, d, _ = launcher.rays(k, pup, zero, w)
            s = _image(launcher.trace(p, d, w), launcher.afocal)
            eys.append(t[:, 1] - ref[1])
            exs.append(s[:, 0] - ref[0])
        out.append(FieldFan(launcher.fields[k], pup, eys, exs))
    return FanResult(out, tuple(wls), unit)


def compute(doc: LensDocument, settings: Settings | None = None
            ) -> AnalysisResult:
    """Modell und alle Analysen für den aktuellen Stand von ``doc``.

    Läuft im Arbeitsthread auf einer Kopie des Dokuments; teilt nichts mit
    anderen Aufträgen (eigenes System, eigener Kern-Aufbau).
    """
    settings = settings or Settings()
    t0 = time.perf_counter()
    use_kern = use_kern_for(doc, settings.engine)
    model = build(doc, engine="kern" if use_kern else
                  ("numpy" if settings.engine == "numpy" else "auto"))
    issues = list(model.issues)
    lay = sp = fan = None
    engine = "kern" if use_kern else "numpy"
    if model.ok:
        if doc.system.ray_aiming == "CHIEF" and not use_kern:
            issues.append(Issue("Warnung", Msg("analyses.aiming_needs_kern")))
        if not use_kern and any(r.kind in ("GRATING", "ABCD")
                                for r in doc.rows):
            issues.append(Issue("Warnung", Msg("k9a.abcd_numpy")))
        try:
            launcher = _Launcher(model, use_kern)
            lay = layout(model, launcher, settings.layout_rays)
            sp = spot(model, launcher, settings.spot_rings)
            fan = ray_fan(model, launcher, settings.fan_rays)
        except Exception as e:  # noqa: BLE001 - Klartext in der Statuszeile
            issues.append(Issue("Warnung", Msg("analyses.failed",
                                               error=kern_message(e))))
        try:                     # Halbdurchmesser beschneidet nicht
            from . import sd_check
            issues.extend(sd_check.issues(model, launcher))
            from . import ray_status
            issues.extend(ray_status.issues(model, launcher))
        except Exception:  # noqa: BLE001 - nur ein Hinweis
            pass
    curves = focal = coeffs = None
    if model.ok and settings.extras:
        from . import extras
        names = {"distortion": "analyses.name.distortion",
                 "axial_color": "analyses.name.axial_color",
                 "coefficients": "analyses.name.coefficients"}
        special = any(r.kind in ("GRATING", "ABCD") for r in doc.rows)
        if special:
            issues.append(Issue("Hinweis", Msg("k9a.no_coefficients")))
        for name, fn in (("distortion", lambda: extras.field_curves(
                model, use_kern=use_kern)),
                ("axial_color", lambda: extras.focal_shift_curve(model)),
                ("coefficients", lambda: extras.aberration_coefficients(
                    model))):
            if special and name == "coefficients":
                continue
            try:
                val = fn()
            except Exception as e:  # noqa: BLE001
                issues.append(Issue("Warnung", Msg(
                    "analyses.extra_failed", name=Msg(names[name]),
                    error=kern_message(e))))
                val = None
            if name == "distortion":
                curves = val
            elif name == "axial_color":
                focal = val
            else:
                coeffs = val
    return AnalysisResult(doc.revision, model, lay, sp, fan, engine,
                          time.perf_counter() - t0, issues, curves, focal,
                          coeffs)
