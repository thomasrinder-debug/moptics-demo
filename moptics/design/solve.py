"""Lösungen auflösen: ein sequentieller Durchlauf von OBJ bis IMA.

Wie in Zemax werden die Zeilen von vorn nach hinten abgearbeitet. Je Zeile:
Pickups (nur von früheren Zeilen), Brechung an der Fläche, dann die Dicke
dahinter (Wert, Pickup oder Lösung M). Dabei laufen zwei paraxiale
Hilfsstrahlen mit (Konvention (y, u), u = Steigung im jeweiligen Medium):

- a: Randstrahl bis auf den Maßstab, aus dem axialen Objektpunkt
  (unendliches Objekt: y = 1, u = 0 vor Fläche 1; endlich: y = 0, u = 1 in
  OBJ),
- b: zweiter, linear unabhängiger Strahl (unendlich: y = 0, u = 1 an
  Fläche 1; endlich: y = 1, u = 0 in OBJ).

Hinter der Blende ist aus a und b die Lage der Eintrittspupille bekannt und
damit der Maßstab s des Randstrahls (Aperturtypen EPD und FLOAT). Die
Lösung M mit Höhe 0 braucht keinen Maßstab.

Brechzahlen: absolute Werte bei der Hauptwellenlänge (Katalogglas relativ zu
Luft mal Ciddor-Luft), wie in :meth:`CompiledSystem.refresh_indices` und im
Kern.

Spiegel (Glas MIRROR): das Medium dahinter ist das Medium davor; für die
paraxiale Rechnung wechselt das Vorzeichen der Brechzahl (n′ = −n), passend
zu den negativen Dicken hinter einer ungeraden Zahl von Spiegeln. Coordinate
Breaks und der Reiter Tilt/Decenter gehen in die paraxiale Rechnung nicht
ein (wie Zemax ohne „Consider Coordinate Breaks“); ein CB wirkt nur mit
seiner Dicke.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

from ..compiled import _absolute_index
from ..materials import AIR, GlassCatalog, Material
from .i18n import Msg
from .document import (
    ABCD_COLUMNS, CB_COLUMNS, CONIC_KINDS, GRATING_COLUMNS, EdgeThickness,
    FNumber, LensDocument, MarginalHeight, Pickup, TiltDecenter,
)

U_EPS = 1e-14


@dataclass
class Issue:
    """Meldung zu einer Zelle oder zum ganzen System.

    ``level``: "Fehler" (kein Rechenmodell) oder "Warnung".
    """

    level: str
    text: str
    row_id: str | None = None
    column: str | None = None

    def __str__(self) -> str:
        where = f" [{self.row_id}.{self.column}]" if self.row_id else ""
        return f"{self.level}: {self.text}{where}"


@dataclass
class Resolved:
    """Ergebnis von :func:`resolve`.

    ``values[id]``: aufgelöste Werte der Zeile (radius, thickness, conic,
    focal_length, glass). ``materials[id]``: Medium hinter der Fläche.
    ``marginal[i]``: Randstrahl hinter Fläche i, (Höhe auf Fläche i+1,
    Steigung dahinter), mit Maßstab; None, wenn der Maßstab unbekannt ist.
    ``scale``: Maßstab des Randstrahls a. ``ep_distance``: Abstand Objekt →
    Eintrittspupille (nur endliches Objekt, sonst None). ``indices``:
    Brechzahl vor Fläche 1 und hinter jeder Fläche, mit Vorzeichen (negativ
    hinter einer ungeraden Zahl von Spiegeln). ``tilts[id]``: wirksame
    (vor, nach) :class:`TiltDecenter` je Zeile; beim CB ist „vor“ der CB
    selbst. ``tilted``: irgendeine Fläche ist verkippt oder dezentriert.
    """

    values: dict = field(default_factory=dict)
    materials: dict = field(default_factory=dict)
    indices: list = field(default_factory=list)
    marginal: list | None = None
    scale: float | None = None
    ep_distance: float | None = None
    tilts: dict = field(default_factory=dict)
    tilted: bool = False
    issues: list = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "Fehler"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == "Warnung"]

    @property
    def ok(self) -> bool:
        return not self.errors


@lru_cache(maxsize=16)
def _catalog(name: str) -> GlassCatalog:
    return GlassCatalog(name)


def find_glass(name: str, catalogs) -> Material:
    """Glas aus den Katalogen in Suchreihenfolge; leer = Luft."""
    if not name or name.upper() == "AIR":
        return AIR
    for cat in catalogs:
        try:
            return _catalog(cat)[name]
        except KeyError:
            continue
    raise KeyError(Msg("solve.glass_not_found", name=repr(name),
                       catalogs=", ".join(catalogs)))


def _index(material: Material, wl: float) -> float:
    return float(_absolute_index(material, wl))


def resolve(doc: LensDocument) -> Resolved:
    """Alle Lösungen in einem Durchlauf auflösen (das Dokument bleibt
    unverändert; :meth:`LensDocument.write_resolved` schreibt die Werte
    zurück)."""
    sd = doc.system
    wl = sd.primary_wavelength
    res = Resolved()
    rows = doc.rows
    n_rows = len(rows)
    infinite = doc.object_infinite
    stop = doc.stop_index
    pos = {r.id: i for i, r in enumerate(rows)}

    def issue(level, text, row=None, col=None):
        res.issues.append(Issue(level, text, row, col))

    # --- Systemdaten prüfen -------------------------------------------------
    at = sd.aperture_type
    if sd.field_type == "ANGLE" and not infinite:
        issue("Warnung", Msg("solve.field_angle_needs_infinite"))
    if sd.field_type == "HEIGHT" and infinite:
        issue("Warnung", Msg("solve.object_height_needs_finite"))
    if at == "NA" and infinite:
        issue("Fehler", Msg("solve.na_needs_finite"))
    if not (math.isfinite(sd.aperture_value) and sd.aperture_value > 0) \
            and at != "FLOAT":
        issue("Fehler", Msg("solve.aperture_value_positive"))

    # --- Durchlauf ----------------------------------------------------------
    n_prev = _index(AIR, wl)
    if infinite:
        a = [1.0, 0.0]
        b = [0.0, 1.0]
    else:
        a = [0.0, 1.0]
        b = [1.0, 0.0]
    scale: float | None = None
    if at == "EPD" and infinite:
        scale = 0.5 * sd.aperture_value
    elif at == "NA" and not infinite:
        scale = sd.aperture_value / n_prev
    marg_unit: list = []            # (y, u) von a hinter jeder Fläche
    res.indices.append(n_prev)

    for i, r in enumerate(rows):
        vals: dict = {}
        res.values[r.id] = vals

        def picked(col, own):
            """Wert einer Spalte mit Pickup auflösen."""
            c = r.cell(col)
            s = c.solve
            if not isinstance(s, Pickup):
                return own
            j = pos.get(s.source)
            if j is None:
                issue("Fehler", Msg("solve.pickup_missing",
                                    source=s.source), r.id, col)
                return own
            if j >= i:
                issue("Fehler", Msg("solve.pickup_order"), r.id, col)
                return own
            src = res.values[s.source].get(col)
            if col == "glass":
                return src
            if col == "radius":
                c_src = 0.0 if math.isinf(src) else 1.0 / src
                cv = s.scale * c_src + s.offset
                return math.inf if cv == 0.0 else 1.0 / cv
            return s.scale * src + s.offset

        for col in ("radius", "conic", "focal_length", "glass",
                    *CB_COLUMNS, *GRATING_COLUMNS, *ABCD_COLUMNS):
            vals[col] = picked(col, r.cell(col).value)
        _tilts(res, r, vals, rows, pos, i, issue)

        mirror = (r.kind in CONIC_KINDS and 0 < i < n_rows - 1
                  and str(vals["glass"]).upper() == "MIRROR")
        if mirror or r.kind == "COORDBRK":
            # Medium bleibt; Spiegel kehrt die Laufrichtung um
            mat = res.materials[rows[i - 1].id] if i > 0 else AIR
            n_next = -n_prev if mirror else n_prev
        else:
            try:
                mat = find_glass(vals["glass"], sd.catalogs)
            except KeyError as e:
                issue("Fehler", e.args[0] if isinstance(e.args[0], Msg)
                      else str(e.args[0]), r.id, "glass")
                mat = AIR
            n_next = math.copysign(_index(mat, wl), n_prev)
        res.materials[r.id] = mat
        res.indices.append(n_next)

        # Maßstab an der Blende (braucht nur die Höhen, die sich bei der
        # Brechung nicht ändern)
        if i == stop:
            if not infinite and abs(a[0]) > U_EPS:
                k = -b[0] / a[0]             # Hauptstrahl = b + k·a
                if abs(k) > U_EPS:
                    res.ep_distance = -1.0 / k
            if scale is None:
                scale = _scale_at_stop(doc, r, a, b, infinite, n_rows, issue)

        # Lösung F: Radius aus der Steigung des Randstrahls dahinter
        if isinstance(r.radius.solve, FNumber) and 0 < i < n_rows - 1:
            fno = r.radius.solve.value
            y, u = a
            if r.kind != "STANDARD":
                issue("Warnung", Msg("solve.f_standard_only"), r.id,
                      "radius")
            elif scale is None:
                issue("Warnung", Msg("solve.f_needs_aperture"), r.id,
                      "radius")
            elif not fno or abs(y) < U_EPS or n_next == n_prev:
                issue("Warnung", Msg("solve.f_undetermined"), r.id,
                      "radius")
            else:
                u_t = -1.0 / (2.0 * fno * scale)
                c = (n_prev * u - n_next * u_t) / (y * (n_next - n_prev))
                vals["radius"] = math.inf if c == 0.0 else 1.0 / c

        # Brechung an der Fläche (OBJ, IMA und CB wirken nicht)
        if 0 < i < n_rows - 1 and r.kind != "COORDBRK":
            for ray in (a, b):
                y, u = ray
                if r.kind == "PARAXIAL":
                    f = vals["focal_length"]
                    phi = 0.0 if math.isinf(f) else 1.0 / f
                    ray[1] = (n_prev * u - y * phi * n_prev) / n_next
                elif r.kind == "ABCD":
                    # y-Matrix (Zemax-Schreibweise, Steigung), ohne n;
                    # ein Gitter wirkt paraxial nur als Grundfläche. Der
                    # Kern nimmt ω = dy/|dz|, hier ist u = dy/dz: mit dem
                    # Laufrichtungszeichen s gilt [[A, sB], [sC, D]] (R3-03)
                    s_dir = math.copysign(1.0, n_prev)
                    ray[0] = (vals["abcd_ay"] * y
                              + s_dir * vals["abcd_by"] * u)
                    ray[1] = (s_dir * vals["abcd_cy"] * y
                              + vals["abcd_dy"] * u)
                else:
                    rad = vals["radius"]
                    c = 0.0 if math.isinf(rad) else 1.0 / rad
                    ray[1] = (n_prev * u - y * c * (n_next - n_prev)) / n_next

        # Dicke
        t_cell = r.thickness
        t = picked("thickness", t_cell.value)
        if isinstance(t_cell.solve, MarginalHeight) and 0 < i < n_rows - 1:
            h = t_cell.solve.height
            y, u = a
            if h != 0.0 and scale is None:
                issue("Warnung", Msg("solve.m_needs_aperture"), r.id,
                      "thickness")
            elif abs(u) < U_EPS:
                issue("Warnung", Msg("solve.m_parallel"), r.id,
                      "thickness")
            else:
                target = h / scale if h != 0.0 else 0.0
                t = (target - y) / u
        if isinstance(t_cell.solve, EdgeThickness) and 0 < i < n_rows - 1:
            t = _edge_thickness(r, rows[i + 1], vals, t_cell.solve, t, issue)
        if i == 0 and infinite:
            vals["thickness"] = math.inf
        else:
            vals["thickness"] = t
            if math.isinf(t):
                issue("Fehler", Msg("solve.infinite_thickness"), r.id,
                      "thickness")
                t = 0.0
            if i < n_rows - 1 and not (i == 0 and infinite):
                for ray in (a, b):
                    ray[0] += t * ray[1]
        marg_unit.append((a[0], a[1]))
        n_prev = n_next

    if res.tilted:
        issue("Hinweis", Msg("solve.tilted_note"))
    res.scale = scale
    if scale is not None:
        res.marginal = [(scale * y, scale * u) for y, u in marg_unit]
    return res


def _tilts(res, r, vals, rows, pos, i, issue) -> None:
    """Wirksame Transformationen vor und nach der Zeile."""
    zero = TiltDecenter()
    if r.kind == "COORDBRK":
        td = TiltDecenter(*(float(vals[c]) for c in CB_COLUMNS), r.order)
        res.tilts[r.id] = (td, zero)
        res.tilted = res.tilted or not td.is_zero
        return
    t = r.tilt
    if t is None:
        res.tilts[r.id] = (zero, zero)
        return
    after = t.after
    if t.after_mode != "EXPLICIT":
        src_id = t.after_source or r.id
        j = pos.get(src_id)
        if j is None or j > i:
            issue("Fehler", Msg("solve.tilt_source_missing",
                                source=src_id), r.id)
            src = zero
        else:
            src = (t if j == i else rows[j].tilt)
            src = src.before if src is not None else zero
        after = src if t.after_mode == "PICKUP" else src.reversed()
    res.tilts[r.id] = (t.before, after)
    res.tilted = res.tilted or not (t.before.is_zero and after.is_zero)


def _sag(radius: float, conic: float, h: float) -> float | None:
    if math.isinf(radius):
        return 0.0
    c = 1.0 / radius
    q = 1.0 - (1.0 + conic) * c * c * h * h
    if q < 0.0:
        return None
    return c * h * h / (1.0 + math.sqrt(q))


def _edge_thickness(r, nxt, vals, solve, t_old, issue):
    """Dicke aus der Randdicke (Lösung E); die nächste Fläche geht mit
    ihrem eingetragenen Radius ein."""
    h = solve.height or max(r.semi_diameter or 0.0, nxt.semi_diameter or 0.0)
    if h <= 0.0:
        issue("Warnung", Msg("solve.e_needs_height"), r.id, "thickness")
        return t_old
    z1 = 0.0 if r.kind in ("PARAXIAL", "ABCD") else _sag(vals["radius"],
                                                vals["conic"], h)
    rad2 = nxt.radius.value if isinstance(nxt.radius.value, float) else math.inf
    z2 = 0.0 if nxt.kind in ("PARAXIAL", "ABCD") else _sag(rad2, nxt.conic.value, h)
    if z1 is None or z2 is None:
        issue("Warnung", Msg("solve.e_surface_too_small", h=float(h)),
              r.id, "thickness")
        return t_old
    return solve.value - z2 + z1


def _scale_at_stop(doc, r, a, b, infinite, n_rows, issue):
    """Maßstab des Randstrahls a aus Aperturtyp und Blende.

    a und b stehen hier hinter der Blendenfläche, ihre Höhen sind die
    Höhen auf der Blende (Brechung ändert y nicht).
    """
    sd = doc.system
    at = sd.aperture_type
    ya, yb = a[0], b[0]
    if at == "FLOAT":
        if r.semi_diameter is None:
            issue("Fehler", Msg("solve.float_needs_sd"), r.id,
                  "semi_diameter")
            return None
        if abs(ya) < U_EPS:
            issue("Fehler", Msg("solve.stop_in_image"), r.id)
            return None
        return r.semi_diameter / abs(ya)
    if at == "EPD" and not infinite:
        if abs(ya) < U_EPS:
            issue("Fehler", Msg("solve.stop_in_image"), r.id)
            return None
        k = -yb / ya                 # Hauptstrahl = b + k·a
        if abs(k) < U_EPS:
            issue("Warnung", Msg("solve.ep_infinite"), r.id)
            return None
        dist = -1.0 / k              # Objekt → Eintrittspupille
        return 0.5 * sd.aperture_value / dist
    return None                      # FNUM: erst nach der Rechnung bekannt
