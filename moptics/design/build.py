"""Vom Dokument zum Rechenmodell.

:func:`build` löst die Lösungen auf (:func:`resolve`), baut daraus ein
neues :class:`OpticalSystem` (nie in place), kompiliert es für alle
Wellenlängen und rechnet die Kenngrößen im Rust-Kern
(:func:`moptics.kern.paraxial`). Ohne gebauten Kern rechnen
:mod:`moptics.paraxial` und die Pupillenformeln aus :mod:`moptics.pupils`.

Das Ergebnis :class:`DesignModel` ist eine unveränderliche Momentaufnahme
einer Revision; ein Rechenauftrag im Hintergrund baut sein eigenes Modell
und teilt nichts mit anderen Aufträgen.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np

from .. import kern
from ..compiled import CompiledSystem
from ..din import to_din
from ..materials import AIR
from ..paraxial import cardinal_points
from ..pupils import _matrix
from ..surfaces import (
    AbcdSurface, CircularAperture, Conic, ConicMirror, DiffractionGrating,
    Plane, ReflectiveGrating, Spherical, ThinLens,
)
from ..system import OpticalSystem
from . import geometry
from .document import ABCD_COLUMNS, LensDocument
from .i18n import Msg, kern_message
from .solve import Issue, Resolved, resolve

_KERN_APERTURE = {"EPD": "epd", "FNUM": "fno", "FLOAT": "float"}


def kern_aperture(doc_system, resolved: Resolved) -> tuple:
    """Aperturtyp für den Kern. NA (objektseitig, endliches Objekt) rechnet
    die Oberfläche selbst in einen EP-Durchmesser um, den Randstrahl unter
    dem realen Winkel arcsin(NA/n):  D = 2·d_EP·tan(arcsin(NA/n))."""
    at = doc_system.aperture_type
    if at == "NA":
        d = resolved.ep_distance
        n = abs(resolved.indices[1]) if len(resolved.indices) > 1 else 1.0
        na = doc_system.aperture_value
        if d is None or not math.isfinite(d) or d == 0.0:
            raise ValueError(Msg("build.na_ep_invalid"))
        if not 0.0 < na < n:
            raise ValueError(Msg("build.na_range"))
        return ("epd", 2.0 * abs(d) * math.tan(math.asin(na / n)))
    kind = _KERN_APERTURE[at]
    return (kind,) if kind == "float" else (kind, doc_system.aperture_value)
AFOCAL_C_REL = 1e-9


@dataclass(frozen=True)
class Characteristics:
    """Paraxiale Kenngrößen bei der Hauptwellenlänge.

    Lagen der Brenn- und Hauptpunkte wie :class:`moptics.paraxial.
    CardinalPoints` (vom ersten bzw. letzten wirksamen Scheitel, + in +z);
    Pupillenlagen ``z_ep``, ``z_xp`` ab Fläche 0 (bei unendlichem Objekt die
    Bezugsebene). Bei afokalen Systemen sind Brennweiten und Brennpunkte
    ``inf``. Nicht berechnete Größen sind ``nan``.
    """

    engine: str                  # "kern" oder "numpy"
    matrix: np.ndarray           # (y, u)-Konvention
    afocal: bool
    efl: float                   # f′
    f_front: float               # f
    bfl: float                   # s_AF′
    ffl: float                   # s_EF
    h: float                     # s_EH
    h_prime: float               # s_AH′
    stop: int
    stop_radius: float
    z_ep: float
    d_ep: float
    z_xp: float
    d_xp: float
    f_number: float
    working_f_number: float
    na_object: float
    na_image: float
    angular_magnification: float

    @property
    def matrix_din(self) -> np.ndarray:
        """Systemmatrix in der Form der Formelsammlung (DIN 1335)."""
        return to_din(self.matrix)

    # Bezeichnungen nach DIN 1335 wie :class:`moptics.din.DinCardinal`
    @property
    def f_prime(self) -> float:
        return self.efl

    @property
    def f(self) -> float:
        return self.f_front

    @property
    def s_EF(self) -> float:
        return self.ffl

    @property
    def s_AF(self) -> float:
        return self.bfl

    @property
    def s_EH(self) -> float:
        return self.h

    @property
    def s_AH(self) -> float:
        return self.h_prime


@dataclass(frozen=True)
class DesignModel:
    """Rechenmodell einer Revision des Dokuments.

    ``system`` und ``compiled`` sind None, wenn das Dokument Fehler hat
    (siehe ``issues``). ``characteristics`` ist None, wenn die
    Paraxialrechnung scheiterte.
    """

    revision: int
    resolved: Resolved
    system: OpticalSystem | None
    compiled: CompiledSystem | None
    wavelengths: tuple
    primary: int
    infinite: bool
    stop: int
    characteristics: Characteristics | None
    issues: list = field(default_factory=list)
    doc_system: object = None       # Kopie der Systemdaten
    doc_rows: tuple = ()            # Kopie der Zeilen
    labels: tuple = ()              # Zeilenköpfe OBJ, 1, STO, …, IMA

    @property
    def ok(self) -> bool:
        return self.system is not None

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "Fehler"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "Warnung"]


def _placement(td):
    from ..system import Placement
    if td.is_zero:
        return None
    return Placement(decenter=(td.decenter_x, td.decenter_y),
                     tilt=(td.tilt_x, td.tilt_y, td.tilt_z), order=td.order)


def build_system_k7(doc: LensDocument, resolved: Resolved) -> OpticalSystem:
    """Wie :func:`build_system`, aber mit den Flächen von K7
    (:class:`CoordinateBreak`, ``before``/``after``): Zemax-Semantik direkt
    im System, eine Fläche je Zeile. Rechnet nur der Kern."""
    from ..surfaces import CoordinateBreak
    s = OpticalSystem(doc.title, ambient=AIR)
    last = len(doc.rows) - 1
    for i, r in enumerate(doc.rows):
        v = resolved.values[r.id]
        mat = resolved.materials[r.id]
        name = r.comment or doc.label(i)
        before, after = resolved.tilts.get(r.id, (None, None))
        if r.kind == "COORDBRK":
            s.add(CoordinateBreak(decenter=(before.decenter_x,
                                            before.decenter_y),
                                  tilt=(before.tilt_x, before.tilt_y,
                                        before.tilt_z),
                                  order=before.order, name=name),
                  v["thickness"], mat)
            continue
        surf, t = _surface(doc, r, v, i, last, name)
        kw = {}
        if before is not None and i > 0:
            kw = dict(before=_placement(before), after=_placement(after))
        s.add(surf, t, mat, **kw)
    return s


def _surface(doc, r, v, i, last, name):
    """Fläche und Dicke einer Zeile (ohne Lage)."""
    if r.aperture is not None:                  # Flächenapertur
        ap = r.aperture.optics_aperture()[0]
    elif (doc.system.aperture_type == "FLOAT" and i == doc.stop_index
          and r.semi_diameter is not None):
        # Float by Stop Size: der Halbdurchmesser der Blende legt die
        # Bündelgröße fest (der Kern liest ihn aus der Blendenapertur)
        ap = CircularAperture(2.0 * r.semi_diameter)
    else:
        # Halbdurchmesser beschneidet nicht (wie Zemax), nur Zeichnung,
        # Randdicke, Linsenkörper; Warnung in :mod:`.sd_check`
        ap = None
    t = v["thickness"]
    if i == 0:
        return Plane(ap, name), (doc.system.object_reference
                                 if doc.object_infinite else t)
    if i == last:
        return Plane(ap, name), 0.0
    if r.kind == "COORDBRK":
        return Plane(None, name), t
    if r.kind == "PARAXIAL":
        return ThinLens(v["focal_length"], ap, name), t
    if r.kind == "ABCD":
        return AbcdSurface(tuple(v[c] for c in ABCD_COLUMNS[:4]),
                           tuple(v[c] for c in ABCD_COLUMNS[4:]), ap,
                           name), t
    if r.kind == "GRATING":
        cls = ReflectiveGrating if r.is_mirror else DiffractionGrating
        return cls(v["lines_per_um"], v["grating_order"], v["radius"],
                   v["conic"], ap, name), t
    if r.is_mirror:
        return ConicMirror(v["radius"], v["conic"], ap, name), t
    if v["conic"] != 0.0:
        return Conic(v["radius"], v["conic"], ap, name), t
    return Spherical(v["radius"], ap, name), t


def _numpy_frames(doc: LensDocument, resolved: Resolved) -> list:
    """Koordinatensysteme für die numpy-Brücke.

    Die numpy-Durchrechnung schneidet jede Fläche, auch die Hilfsebene
    eines Coordinate Break, und nur in Laufrichtung. Läge die Ebene am Ort
    des CB, fiele sie mit einem gekippten Spiegel dahinter zusammen, und
    die Hälfte der Strahlen träfe ihn „rückwärts“. Die Ebene des CB rückt
    deshalb in die Mitte des längeren angrenzenden Wegstücks, senkrecht zu
    dessen Achse. Am Strahlengang ändert das nichts; der K7-Kern rechnet
    CBs ohne Schnitt.
    """
    fr = geometry.frames(doc.rows, resolved, doc.system.object_reference)
    out = list(fr)
    for i, r in enumerate(doc.rows):
        if r.kind != "COORDBRK" or i == 0:
            continue
        t_in = resolved.values[doc.rows[i - 1].id]["thickness"]
        if i == 1 and math.isinf(t_in):
            t_in = doc.system.object_reference
        t_out = resolved.values[r.id]["thickness"]
        if abs(t_in) >= abs(t_out):
            a = fr[i - 1]
            o = a.o_after + a.R_after @ np.array([0.0, 0.0, t_in / 2])
            R = a.R_after
        else:
            c = fr[i]
            o = c.o_after + c.R_after @ np.array([0.0, 0.0, t_out / 2])
            R = c.R_after
        out[i] = geometry.Frame(o, R, o, R, fr[i].direction)
    return out


def build_system(doc: LensDocument, resolved: Resolved,
                 coaxial: bool = False) -> OpticalSystem:
    """``OpticalSystem`` aus den aufgelösten Werten (eine Fläche je Zeile).

    Strahlen beschneidet nur eine ausdrücklich gesetzte Flächenapertur
    (``SurfaceRow.aperture``); der Halbdurchmesser, automatisch oder fest
    (U), beschneidet nicht (wie Zemax). Ausnahme Aperturtyp FLOAT: der
    Halbdurchmesser der Blende wird zur Kreisapertur, er legt die
    Bündelgröße fest. Bei unendlichem Objekt wird OBJ zur
    Bezugsebene im Abstand ``object_reference`` vor Fläche 1.

    Spiegel (Glas MIRROR) werden :class:`ConicMirror` im gleichen Medium,
    ein Coordinate Break eine unsichtbare Ebene ohne Apertur. Kippungen und
    Dezentrierungen (CB, Reiter Tilt/Decenter) gehen über die
    Koordinatensysteme aus :func:`geometry.frames` als Übergang von Fläche
    zu Fläche ein (Tilt und Decenter des Eintrags, z-Anteil in der Dicke
    der vorigen Fläche); hinter Spiegeln bleibt ``fold`` aus, die Dicken
    sind negativ wie in Zemax. ``coaxial=True``: ohne alle Kippungen (für
    die Paraxialrechnung, wie Zemax ohne „Consider Coordinate Breaks“).
    """
    s = OpticalSystem(doc.title, ambient=AIR)
    last = len(doc.rows) - 1
    tilted = resolved.tilted and not coaxial
    fr = (_numpy_frames(doc, resolved) if tilted else None)
    # Ersatzsystem für die Paraxialrechnung mit Spiegeln: gefaltet (fold),
    # Radien und Dicken in Lichtrichtung. Die numpy-Paraxialrechnung zählt
    # Dicken hinter einem zweiten Spiegel ohne fold falsch.
    unfold = coaxial and any(r.is_mirror for r in doc.rows)
    direction = 1.0
    for i, r in enumerate(doc.rows):
        v = resolved.values[r.id]
        mat = resolved.materials[r.id]
        name = r.comment or doc.label(i)
        if unfold:
            v = dict(v)
            if v.get("radius") is not None:     # Brennweite bleibt
                v["radius"] = v["radius"] * direction
            if r.is_mirror:
                direction = -direction
            v["thickness"] = v["thickness"] * direction
        surf, t = _surface(doc, r, v, i, last, name)
        if unfold:
            s.add(surf, t, mat, fold=r.is_mirror)
            continue
        tilt, dec = (0.0, 0.0, 0.0), (0.0, 0.0)
        if tilted and i > 0:
            Rrel, tv = geometry.relative(fr[i - 1], fr[i])
            tilt = geometry.euler_zyx(Rrel.T)
            dec = (float(tv[0]), float(tv[1]))
            s.entries[i - 1].thickness = float(tv[2])
        s.add(surf, t, mat, tilt=tilt, decenter=dec)
    return s


def build(doc: LensDocument, engine: str = "auto") -> DesignModel:
    """Dokument auflösen, System bauen, Kenngrößen rechnen.

    ``engine``: "auto" (Kern, sonst numpy), "kern" oder "numpy".
    """
    resolved = resolve(doc)
    issues = list(resolved.issues)
    for i, r in enumerate(doc.rows):
        if r.aperture is not None and r.aperture.optics_aperture()[1]:
            issues.append(Issue("Hinweis", Msg("aperture.approx",
                                               row=doc.label(i))))
        if r.kind == "GRATING":
            issues.append(Issue("Hinweis", Msg("k9a.grating_paraxial",
                                               row=doc.label(i))))
        elif r.kind == "ABCD" and any(
                r.cell(a).value != r.cell(b).value
                for a, b in zip(ABCD_COLUMNS[:4], ABCD_COLUMNS[4:])):
            issues.append(Issue("Hinweis", Msg("k9a.abcd_xy",
                                               row=doc.label(i))))
    snap = dict(doc_system=copy.deepcopy(doc.system),
                doc_rows=tuple(copy.deepcopy(doc.rows)),
                labels=tuple(doc.label(i) for i in range(len(doc.rows))))
    sd = doc.system
    wls = tuple(sd.wavelength_values)
    infinite = doc.object_infinite
    stop = doc.stop_index
    if not resolved.ok:
        return DesignModel(doc.revision, resolved, None, None, wls,
                           sd.primary, infinite, stop, None, issues, **snap)
    if getattr(doc, "read_only", False):
        # Demo: Systeme über der Grenze nur als Tabelle, ohne Rechnung
        issues.append(Issue("Fehler", doc.read_only_message()))
        return DesignModel(doc.revision, resolved, None, None, wls,
                           sd.primary, infinite, stop, None, issues, **snap)
    k7 = False
    # Jeder Coordinate Break, auch ein neutraler, geht im Kernbetrieb als
    # CoordinateBreak in das System; als Ebene würde er geschnitten und
    # hinter einem Spiegel Strahlen abschneiden (R3-01)
    has_cb = any(r.kind == "COORDBRK" for r in doc.rows[1:-1])
    if (resolved.tilted or has_cb) and engine != "numpy":
        from .analyses import kern_k7
        k7 = kern_k7()
    system = (build_system_k7(doc, resolved) if k7
              else build_system(doc, resolved))
    cs = system.compile(list(wls))
    # Paraxialrechnung ohne Kippungen (wie Zemax ohne „Consider Coordinate
    # Breaks“), Spiegel gefaltet
    mirrors = any(r.is_mirror for r in doc.rows)
    para = (build_system(doc, resolved, coaxial=True)
            if resolved.tilted or mirrors else system)
    cs_para = para.compile(list(wls)) if para is not system else cs
    field_max = max((abs(float(y)) for y, _ in sd.fields), default=0.0)

    use_kern = engine == "kern" or (engine == "auto" and kern.available())
    chars = None
    try:
        if use_kern:
            chars = _characteristics_kern(doc, cs_para, infinite, field_max,
                                          stop, resolved)
        else:
            chars = _characteristics_numpy(doc, para, infinite, stop,
                                           resolved)
    except Exception as e:  # noqa: BLE001 - Klartext für die Statuszeile
        issues.append(Issue("Warnung", Msg("build.paraxial_failed",
                                           error=kern_message(e))))
    if chars is not None and chars.afocal and not sd.afocal:
        issues.append(Issue("Warnung", Msg("build.afocal")))
    return DesignModel(doc.revision, resolved, system, cs, wls, sd.primary,
                       infinite, stop, chars, issues, **snap)


def _characteristics_kern(doc, cs, infinite, field_max, stop, resolved):
    sd = doc.system
    aperture = kern_aperture(sd, resolved)
    p = kern.paraxial(cs, aperture, infinite=infinite, field=field_max,
                      stop=stop, wl_index=sd.primary)
    c = p.cardinal
    inf = math.inf
    if c is None:
        efl = f_front = bfl = ffl = h = h_prime = inf
    else:
        efl, f_front, bfl = c["efl"], c["f_front"], c["bfl"]
        ffl, h, h_prime = c["ffl"], c["h"], c["h_prime"]
    return Characteristics(
        "kern", p.matrix, bool(p.afocal), efl, f_front, bfl, ffl, h, h_prime,
        p.stop, p.stop_radius, p.z_ep, p.d_ep, p.z_xp, p.d_xp, p.f_number,
        p.working_f_number, p.na_object, p.na_image,
        p.angular_magnification)


def _characteristics_numpy(doc, system, infinite, stop, resolved):
    """Fallback ohne Kern: Kardinalpunkte und Pupillen."""
    sd = doc.system
    wl = sd.primary_wavelength
    nan, inf = math.nan, math.inf
    try:
        cp = cardinal_points(system, wl)
        afocal = False
        M = cp.matrix
        efl, f_front, bfl, ffl = cp.efl, cp.ffl_eff, cp.bfl, cp.ffl
        h, h_prime = cp.h, cp.h_prime
    except ValueError:                       # afokal
        from ..paraxial import system_matrix
        M = system_matrix(system, wl)
        afocal = True
        efl = f_front = bfl = ffl = h = h_prime = inf
    z = system.surface_z()
    A, B = _matrix(system, wl, 0, stop)[0]
    z_ep = float(z[0] + B / A)
    if sd.aperture_type == "EPD":
        d_ep = sd.aperture_value
        d_stop = d_ep * abs(A)
    elif sd.aperture_type == "FLOAT":
        d_stop = 2.0 * doc.rows[stop].semi_diameter
        d_ep = d_stop / abs(A)
    elif sd.aperture_type == "FNUM" and not afocal:
        d_ep = abs(efl) / sd.aperture_value
        d_stop = d_ep * abs(A)
    elif sd.aperture_type == "NA":
        d_ep = kern_aperture(sd, resolved)[1]
        d_stop = d_ep * abs(A)
    else:
        raise ValueError(Msg("build.aperture_not_applicable",
                             type=sd.aperture_type))
    last = len(system) - 1
    M2 = _matrix(system, wl, stop, last)
    z_xp = float(z[last] - M2[0, 1] / M2[1, 1])
    d_xp = float(d_stop * abs(np.linalg.det(M2) / M2[1, 1]))
    fno = abs(efl) / d_ep if not afocal else nan
    return Characteristics(
        "numpy", np.asarray(M, dtype=float), afocal, efl, f_front, bfl, ffl,
        h, h_prime, stop, 0.5 * d_stop, z_ep, d_ep, z_xp, d_xp, fno, nan,
        nan, nan, nan)
