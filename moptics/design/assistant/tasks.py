"""Aufgaben des Assistenten „Neues System“ (GUI_KONZEPT B.15.3, B.15.10).

Jede Aufgabe beschreibt ihre Eingaben (:class:`Input`) und baut daraus
ein :class:`~moptics.design.document.LensDocument`. Die Oberfläche baut
ihre Formulare allein aus diesen Beschreibungen; eine neue Aufgabe braucht
keinen Qt-Code. Texte (Namen, Beschriftungen, Hilfen) stehen im Katalog
``design/data/i18n/assistent.toml`` unter ``assistant.*``; Lichtquellen in
``design/data/lichtquellen.toml``.

Grundsatz: Der Assistent verdeckt nichts. Das Ergebnis ist ein gewöhnliches
Dokument mit Zeilen, Lösungen und Systemdaten, wie man es auch von Hand
eingeben könnte. Die Eingaben stehen zusätzlich in ``doc.assistant``
(sprachneutral, für „Eckdaten ändern“).

Startsysteme sind Vorschläge zum Weiterarbeiten, keine optimierten Systeme.
Die Linsen werden mit einer kleinen Paraxialrechnung (Matrizen nach
DIN 1335, Brechzahl bei der Hauptwellenlänge) auf die gewünschte
Brennweite gebracht; die Bildweite übernimmt die Lösung M.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import lens_tools
from ..document import (
    MIRROR, WL_C, WL_D, WL_F, Cell, LensDocument, MarginalHeight, Pickup,
    SurfaceRow, SystemData, max_surfaces,
)
from ..i18n import Msg, t
from ..solve import find_glass

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

DATA = Path(__file__).parent.parent / "data"
EDGE = 1.0          # Randdicke der Startlinsen in mm
MIN_CENTER = 2.0    # kleinste Mittendicke in mm


# ---------------------------------------------------------------------------
# Beschreibung der Eingaben
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Input:
    """Eine Eingabe einer Aufgabe.

    ``kind``: "number" (Zahl mit Einheit), "numbers" (bis zu drei Zahlen,
    durch Semikolon getrennt), "choice" (Auswahl aus ``choices``),
    "glass" (Glasname), "source" (Lichtquelle), "bool".
    ``visible``: (Schlüssel, Wert) – nur sichtbar, wenn die andere Eingabe
    diesen Wert hat. Beschriftung: ``assistant.input.<key>``, Hilfe:
    ``assistant.help.<key>`` (falls vorhanden), Auswahltexte:
    ``assistant.choice.<key>.<wert>``.
    """

    key: str
    kind: str
    default: object
    unit: str = ""
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None
    visible: tuple | None = None
    positive: bool = False          # > 0 verlangt (sonst ≥ minimum)

    @property
    def label(self) -> str:
        return t(f"assistant.input.{self.key}")

    @property
    def help(self) -> str:
        from ..i18n import catalog
        key = f"assistant.help.{self.key}"
        return t(key) if key in catalog() else ""

    def choice_label(self, value) -> str:
        return t(f"assistant.choice.{self.key}.{value}")


@dataclass(frozen=True)
class Task:
    """Eine Aufgabe des Assistenten."""

    id: str
    inputs: tuple
    builder: Callable[[dict], LensDocument]
    skript: tuple = ()
    fold: bool = True               # Option „Strahlengang falten“
    source: str = "visible"         # Vorgabe der Lichtquelle

    @property
    def name(self) -> str:
        return t(f"assistant.task.{self.id}.name")

    @property
    def summary(self) -> str:
        return t(f"assistant.task.{self.id}.summary")

    @property
    def description(self) -> str:
        return t(f"assistant.task.{self.id}.description")

    def all_inputs(self) -> tuple:
        extra = (Input("source", "source", self.source),)
        if self.fold:
            extra += FOLD_INPUTS
        return tuple(self.inputs) + extra

    def defaults(self) -> dict:
        return {i.key: i.default for i in self.all_inputs()}

    def visible(self, inp: Input, values: dict) -> bool:
        if inp.visible is None:
            return True
        k, v = inp.visible
        return values.get(k) == v


FOLD_INPUTS = (
    Input("fold", "bool", False),
    Input("fold_angle", "number", 90.0, "°", minimum=10.0, maximum=170.0,
          visible=("fold", True)),
    Input("fold_distance", "number", 30.0, "mm", positive=True,
          visible=("fold", True)),
)


# ---------------------------------------------------------------------------
# Lichtquellen
# ---------------------------------------------------------------------------
def light_sources() -> dict[str, dict]:
    """Lichtquellen aus ``lichtquellen.toml``: id → {"wellenlaengen": […],
    "primaer": i}. Namen im Katalog unter ``assistant.source.<id>``."""
    with open(DATA / "lichtquellen.toml", "rb") as f:
        return tomllib.load(f)


def source_name(sid: str) -> str:
    return t(f"assistant.source.{sid}")


def wavelengths_of(sid: str) -> tuple[list, int]:
    src = light_sources()[sid]
    wls = [(float(w), 1.0) for w in src["wellenlaengen"]]
    return wls, int(src.get("primaer", 0))


# ---------------------------------------------------------------------------
# Paraxiale Hilfen (Matrizen nach DIN 1335: (y, n·u))
# ---------------------------------------------------------------------------
def _n(glass: str, wl: float, catalogs) -> float:
    if not glass or glass == MIRROR:
        return 1.0
    return float(find_glass(glass, catalogs)(wl))


def _abcd(surfaces, wl, catalogs):
    """Matrix vom ersten bis zum letzten Scheitel. ``surfaces``: Liste
    (Radius, Dicke danach, Glas danach); die Dicke der letzten Fläche
    zählt nicht."""
    a, b, c, d = 1.0, 0.0, 0.0, 1.0
    n1 = 1.0
    for k, (r, th, g) in enumerate(surfaces):
        n2 = _n(g, wl, catalogs)
        phi = 0.0 if math.isinf(r) else (n2 - n1) / r
        # Brechung [[1,0],[-phi,1]] · M
        a, b, c, d = a, b, c - phi * a, d - phi * b
        if k < len(surfaces) - 1:
            # Übergang [[1, th/n2],[0,1]] · M
            a, b = a + th / n2 * c, b + th / n2 * d
        n1 = n2
    return a, b, c, d


def cardinal(surfaces, wl, catalogs) -> dict:
    """f′, bildseitige (s_AF′) und objektseitige (s_EF)
    Brennpunktschnittweite eines Elements in Luft."""
    a, b, c, d = _abcd(surfaces, wl, catalogs)
    if abs(c) < 1e-15:
        return {"f": math.inf, "s_af": math.inf, "s_ef": -math.inf}
    return {"f": -1.0 / c, "s_af": -a / c, "s_ef": d / c}


def _sag(r: float, h: float) -> float:
    if math.isinf(r):
        return 0.0
    c = 1.0 / r
    x = 1.0 - c * c * h * h
    if x <= 0:
        raise ValueError(t("assistant.error.lens_too_strong"))
    return c * h * h / (1.0 + math.sqrt(x))


def _round_up(x: float, step: float = 0.5) -> float:
    return math.ceil(x / step - 1e-9) * step


def _center_thickness(r1: float, r2: float, h: float) -> float:
    """Mittendicke für Randdicke EDGE bei Höhe h (Sammellinse) bzw.
    MIN_CENTER (Zerstreuungslinse)."""
    d = EDGE + _sag(r1, h) - _sag(r2, h)
    return _round_up(max(MIN_CENTER, d))


def _scale_to_f(surfaces, f_target, wl, catalogs, steps=8):
    """Radien so skalieren, dass f′ des Elements f_target ist (Dicken
    bleiben). Konvergiert für Linsen mit dünnen Gliedern schnell."""
    s = list(surfaces)
    for _ in range(steps):
        f = cardinal(s, wl, catalogs)["f"]
        k = f_target / f
        if abs(k - 1.0) < 1e-12:
            break
        s = [((r if math.isinf(r) else r * k), th, g) for r, th, g in s]
    return s


def singlet(f: float, h: float, glass: str, form: str, wl: float,
            catalogs) -> list:
    """Einzellinse mit Brennweite f (auch negativ) für Halbhöhe h.

    ``form``: "plano" (plankonvex/plankonkav, gekrümmte Seite zuerst),
    "plano_rev" (ebene Seite zuerst), "bi" (symmetrisch)."""
    n = _n(glass, wl, catalogs)
    if form == "bi":
        r1 = 2.0 * (n - 1.0) * f
        r2 = -r1
    elif form == "plano":
        r1, r2 = (n - 1.0) * f, math.inf
    elif form == "plano_rev":
        r1, r2 = math.inf, -(n - 1.0) * f
    else:
        raise ValueError(form)
    d = _center_thickness(r1, r2, h) if f > 0 else MIN_CENTER
    s = [(r1, d, glass), (r2, 0.0, "")]
    s = _scale_to_f(s, f, wl, catalogs)
    if f > 0:                      # Randdicke nach dem Skalieren prüfen
        d2 = _center_thickness(s[0][0], s[1][0], h)
        if d2 > d:
            s = _scale_to_f([(s[0][0], d2, glass), s[1]], f, wl, catalogs)
    return s


def abbe(glass: str, catalogs) -> float:
    m = find_glass(glass, catalogs)
    nd, nf, nc = float(m(WL_D)), float(m(WL_F)), float(m(WL_C))
    return (nd - 1.0) / (nf - nc)


def achromat_surfaces(f: float, h: float, crown: str, flint: str, wl: float,
                      catalogs) -> list:
    """Verkitteter Achromat (Kronglas vorn, symmetrisch bikonvex), dünne
    Auslegung nach φ1/ν1 + φ2/ν2 = 0, dann auf f′ skaliert."""
    from ...aberrations import achromat_powers
    v1, v2 = abbe(crown, catalogs), abbe(flint, catalogs)
    if abs(v1 - v2) < 1.0:
        raise ValueError(t("assistant.error.same_abbe", v1=v1, v2=v2))
    f1, f2 = achromat_powers(f, v1, v2)
    n1, n2 = _n(crown, wl, catalogs), _n(flint, wl, catalogs)
    r1 = 2.0 * (n1 - 1.0) * f1
    r2 = -r1
    c3 = 1.0 / r2 - 1.0 / (f2 * (n2 - 1.0))
    r3 = math.inf if abs(c3) < 1e-15 else 1.0 / c3
    d1 = _center_thickness(r1, r2, h)
    d2 = _round_up(max(MIN_CENTER, EDGE + _sag(r2, h) - _sag(r3, h))) \
        if f2 > 0 else MIN_CENTER
    s = [(r1, d1, crown), (r2, d2, flint), (r3, 0.0, "")]
    return _scale_to_f(s, f, wl, catalogs)


# ---------------------------------------------------------------------------
# Bau von Dokumenten
# ---------------------------------------------------------------------------
class _Rows:
    """Zeilen fortlaufend anlegen."""

    def __init__(self, object_thickness=math.inf, object_comment=None):
        self.rows = [SurfaceRow("s0", comment=object_comment or t(
            "assistant.row.object"), thickness=Cell(object_thickness))]

    def add(self, **kw) -> SurfaceRow:
        r = SurfaceRow(f"s{len(self.rows)}", **kw)
        self.rows.append(r)
        return r

    def lens(self, surfaces, comment: str, gap_after: float,
             stop_first=False, focus=False):
        for k, (r, th, g) in enumerate(surfaces):
            last = k == len(surfaces) - 1
            thick = Cell(gap_after, MarginalHeight(0.0) if focus else None) \
                if last else Cell(th)
            name = f"{comment} {k + 1}" if len(surfaces) > 1 else comment
            self.add(comment=name, radius=Cell(r), thickness=thick,
                     glass=Cell(g), is_stop=stop_first and k == 0)

    def image(self):
        self.add(comment=t("assistant.row.image"))
        return self.rows


def _fields_angle(values) -> list:
    return [(float(a), 1.0) for a in values]


def _system(values, task: Task, **kw) -> SystemData:
    wls, primary = wavelengths_of(values.get("source", task.source))
    sd = SystemData(wavelengths=wls, primary=primary, **kw)
    sd.validate()
    return sd


def _aperture_inf(values) -> tuple[str, float]:
    """Öffnung bei Objekt im Unendlichen: Durchmesser oder Blendenzahl."""
    if values["aperture"] == "diameter":
        return "EPD", float(values["diameter"])
    return "FNUM", float(values["f_number"])


def _beam_radius(values, f) -> float:
    if values["aperture"] == "diameter":
        return 0.5 * float(values["diameter"])
    return 0.5 * abs(f) / float(values["f_number"])


def _lens_height(beam: float, f: float, angles, s_to_lens=0.0) -> float:
    a = max((abs(float(x)) for x in angles), default=0.0)
    return 1.1 * (beam + s_to_lens * math.tan(math.radians(a))) + 0.5


# --- Aufgaben ---------------------------------------------------------------
def build_collimator(v: dict, task: Task) -> LensDocument:
    cats = ["SCHOTT"]
    wls, p = wavelengths_of(v["source"])
    wl = wls[p][0]
    f = float(v["focal_length"])
    if v["source_spec"] == "divergence":
        half = 0.5 * float(v["divergence"])
        na = math.sin(math.radians(half))
    else:
        na = float(v["na"])
        half = math.degrees(math.asin(na))
    h = _lens_height(f * math.tan(math.radians(half)), f, [])
    s = singlet(f, h, v["glass"], "plano_rev", wl, cats)
    card = cardinal(s, wl, cats)
    obj = -card["s_ef"]
    rows = _Rows(obj, t("assistant.row.diode"))
    rows.lens(s, t("assistant.row.lens"), 50.0, stop_first=True)
    rows = rows.image()
    sd = _system(v, task, aperture_type="NA", aperture_value=round(na, 6),
                 field_type="HEIGHT", fields=[(0.0, 1.0)], afocal=True)
    return LensDocument(task.name, sd, rows)


def build_focusing(v: dict, task: Task) -> LensDocument:
    cats = ["SCHOTT"]
    wls, p = wavelengths_of(v["source"])
    wl = wls[p][0]
    f = float(v["focal_length"])
    angles = v["field_angles"]
    h = _lens_height(_beam_radius(v, f), f, angles)
    s = singlet(f, h, v["glass"], v["form"], wl, cats)
    rows = _Rows()
    rows.lens(s, t("assistant.row.lens"), f, stop_first=True, focus=True)
    at, av = _aperture_inf(v)
    sd = _system(v, task, aperture_type=at, aperture_value=av,
                 fields=_fields_angle(angles))
    return LensDocument(task.name, sd, rows.image())


def build_achromat(v: dict, task: Task) -> LensDocument:
    cats = ["SCHOTT"]
    wls, p = wavelengths_of(v["source"])
    wl = wls[p][0]
    f = float(v["focal_length"])
    angles = v["field_angles"]
    h = _lens_height(_beam_radius(v, f), f, angles)
    s = achromat_surfaces(f, h, v["crown"], v["flint"], wl, cats)
    rows = _Rows()
    rows.lens(s, t("assistant.row.achromat"), f, stop_first=True,
              focus=True)
    at, av = _aperture_inf(v)
    sd = _system(v, task, aperture_type=at, aperture_value=av,
                 fields=_fields_angle(angles))
    return LensDocument(task.name, sd, rows.image())


def _telescope(v: dict, task: Task, galilean: bool) -> LensDocument:
    cats = ["SCHOTT"]
    wls, p = wavelengths_of(v["source"])
    wl = wls[p][0]
    gamma = float(v["magnification"])
    f1 = float(v["objective_f"])
    f2 = (-1.0 if galilean else 1.0) * f1 / gamma
    D = float(v["diameter"])
    ang = float(v["field_angle"])
    rows = _Rows()
    eye_relief = abs(f2)
    if v["lenses"] == "ideal":
        rows.add(comment=t("assistant.row.objective"), kind="PARAXIAL",
                 focal_length=Cell(f1), thickness=Cell(f1 + f2),
                 is_stop=True)
        rows.add(comment=t("assistant.row.eyepiece"), kind="PARAXIAL",
                 focal_length=Cell(f2), thickness=Cell(eye_relief))
    else:
        h1 = _lens_height(0.5 * D, f1, [ang])
        obj = achromat_surfaces(f1, h1, "N-BK7", "N-SF5", wl, cats)
        # Okular: Bündel D/Γ plus Hauptstrahlhöhe (f1 + f2)·tan(Feldwinkel)
        h2 = _lens_height(0.5 * D / gamma, f2, [ang],
                          s_to_lens=abs(f1 + f2))
        if galilean:
            eye = singlet(f2, h2, "N-BK7", "bi", wl, cats)
        else:
            eye = achromat_surfaces(f2, h2, "N-BK7", "N-SF5", wl, cats)
            eye = [(-r if not math.isinf(r) else r, th, g)
                   for r, th, g in _reverse(eye)]
            eye = _scale_to_f(eye, f2, wl, cats)
        c1 = cardinal(obj, wl, cats)
        c2 = cardinal(eye, wl, cats)
        gap = c1["s_af"] - c2["s_ef"]
        if gap <= 0:
            raise ValueError(t("assistant.error.telescope_gap"))
        rows.lens(obj, t("assistant.row.objective"), gap, stop_first=True)
        rows.lens(eye, t("assistant.row.eyepiece"), eye_relief)
    sd = _system(v, task, aperture_type="EPD", aperture_value=D,
                 fields=[(0.0, 1.0), (0.5 * ang, 1.0), (ang, 1.0)],
                 afocal=True)
    return LensDocument(task.name, sd, rows.image())


def _reverse(surfaces):
    """Element umdrehen: Reihenfolge und Gläser tauschen (Radien negiert
    der Aufrufer)."""
    rs = [r for r, _, _ in surfaces][::-1]
    th = [x for _, x, _ in surfaces][:-1][::-1] + [0.0]
    gl = [g for _, _, g in surfaces][:-1][::-1] + [""]
    return list(zip(rs, th, gl))


def build_kepler(v, task):
    return _telescope(v, task, galilean=False)


def build_galilean(v, task):
    return _telescope(v, task, galilean=True)


def build_magnifier(v: dict, task: Task) -> LensDocument:
    cats = ["SCHOTT"]
    wls, p = wavelengths_of(v["source"])
    wl = wls[p][0]
    if v["spec"] == "magnification":
        f = 250.0 / float(v["magnification"])
    else:
        f = float(v["focal_length"])
    y = float(v["object_height"])
    pupil = float(v["eye_pupil"])
    eye = float(v["eye_distance"])
    # Sehwinkel des Randes ≈ y/f; die Linse muss Pupille und Feld fassen
    h = 1.1 * (0.5 * pupil + eye * y / f) + 0.5
    s = singlet(f, h, v["glass"], "bi", wl, cats)
    card = cardinal(s, wl, cats)
    rows = _Rows(-card["s_ef"], t("assistant.row.object_plane"))
    rows.lens(s, t("assistant.row.lens"), eye)
    rows.add(comment=t("assistant.row.eye_pupil"), thickness=Cell(10.0),
             semi_diameter=0.5 * pupil, is_stop=True)
    sd = _system(v, task, aperture_type="FLOAT", aperture_value=pupil,
                 field_type="HEIGHT",
                 fields=[(0.0, 1.0), (0.5 * y, 1.0), (y, 1.0)], afocal=True)
    return LensDocument(task.name, sd, rows.image())


def build_newton(v: dict, task: Task) -> LensDocument:
    D = float(v["diameter"])
    if v["aperture"] == "f_number":
        f = D * float(v["f_number"])
    else:
        f = float(v["focal_length"])
    dist = float(v["secondary_distance"])
    if not 0 < dist < f:
        raise ValueError(t("assistant.error.secondary_distance", f=f))
    angles = v["field_angles"]
    # Bündel am Fangspiegel: Durchmesser D·(f−dist)/f plus Feld, unter 45°
    a = max((abs(float(x)) for x in angles), default=0.0)
    beam = 0.5 * D * (f - dist) / f + (f - dist) * math.tan(math.radians(a))
    rows = [
        SurfaceRow("s0", comment=t("assistant.row.object"),
                   thickness=Cell(math.inf)),
        SurfaceRow("s1", comment=t("assistant.row.primary"),
                   radius=Cell(-2.0 * f), conic=Cell(-1.0),
                   thickness=Cell(-dist), glass=Cell(MIRROR),
                   semi_diameter=_round_up(0.51 * D + 0.5, 1.0),
                   is_stop=True),
        SurfaceRow("s2", kind="COORDBRK", comment=t("assistant.row.fold_in"),
                   tilt_x=Cell(45.0)),
        SurfaceRow("s3", comment=t("assistant.row.secondary"),
                   glass=Cell(MIRROR),
                   semi_diameter=_round_up(2.0 * beam + 1.0, 1.0)),
        SurfaceRow("s4", kind="COORDBRK", comment=t("assistant.row.fold_out"),
                   tilt_x=Cell(45.0, Pickup("s2")),
                   thickness=Cell(f - dist, MarginalHeight(0.0))),
        SurfaceRow("s5", comment=t("assistant.row.image")),
    ]
    sd = _system(v, task, aperture_type="EPD", aperture_value=D,
                 fields=_fields_angle(angles), object_reference=100.0)
    return LensDocument(task.name, sd, rows)


def _fold(doc: LensDocument, angle: float, distance: float) -> None:
    """Strahlengang im letzten Luftraum vor der Bildebene falten (wie
    ``examples.fold_mirror``): Hilfsfläche nach ``distance`` mm, Werkzeug
    „Faltspiegel einfügen“, Lösung M wieder auf den Abstand zum Bild."""
    last = len(doc.rows) - 2
    r = doc.rows[last]
    focus = r.thickness.solve is not None
    if focus:
        from ..solve import resolve
        res = resolve(doc)
        gap = float(res.values[r.id]["thickness"])
        doc.set_solve(r.id, "thickness", None)
    else:
        gap = float(r.thickness.value)
    if not 0 < distance < gap:
        raise ValueError(t("assistant.error.fold_distance", gap=gap))
    doc.set_value(r.id, "thickness", distance)
    dummy = doc.insert_row(last + 1, comment=t("assistant.row.fold_mirror"),
                           thickness=gap - distance)
    lens_tools.add_fold_mirror(doc, dummy, angle, "X")
    if focus:
        doc.set_solve(len(doc.rows) - 2, "thickness", MarginalHeight(0.0))


# ---------------------------------------------------------------------------
# Aufgabenliste
# ---------------------------------------------------------------------------
_APERTURE_INF = (
    Input("aperture", "choice", "diameter",
          choices=("diameter", "f_number")),
    Input("diameter", "number", 10.0, "mm", positive=True,
          visible=("aperture", "diameter")),
    Input("f_number", "number", 10.0, "", minimum=0.7,
          visible=("aperture", "f_number")),
)
_FIELDS = Input("field_angles", "numbers", (0.0,), "°", minimum=-60.0,
                maximum=60.0)

TASKS: dict[str, Task] = {}


def _task(task: Task) -> Task:
    TASKS[task.id] = task
    return task


_task(Task("collimator", (
    Input("focal_length", "number", 10.0, "mm", positive=True),
    Input("source_spec", "choice", "divergence",
          choices=("divergence", "na")),
    Input("divergence", "number", 20.0, "°", minimum=0.1, maximum=120.0,
          visible=("source_spec", "divergence")),
    Input("na", "number", 0.17, "", minimum=0.001, maximum=0.9,
          visible=("source_spec", "na")),
    Input("glass", "glass", "N-BK7"),
), build_collimator, ("sec:KollimatorDuenn", "sec:LaserdiodeGauss",
                      "sec:KollimatorOeffnung"), source="ld650"))

_task(Task("focusing", (
    Input("focal_length", "number", 100.0, "mm", positive=True),
    *_APERTURE_INF,
    _FIELDS,
    Input("glass", "glass", "N-BK7"),
    Input("form", "choice", "plano", choices=("plano", "bi")),
), build_focusing, ("sec:Fokussierung", "sec:Durchbiegung"),
    source="hene"))

_task(Task("achromat", (
    Input("focal_length", "number", 100.0, "mm", positive=True),
    *_APERTURE_INF[:1],
    Input("diameter", "number", 20.0, "mm", positive=True,
          visible=("aperture", "diameter")),
    Input("f_number", "number", 5.0, "", minimum=0.7,
          visible=("aperture", "f_number")),
    Input("field_angles", "numbers", (0.0, 1.0, 2.0), "°", minimum=-60.0,
          maximum=60.0),
    Input("crown", "glass", "N-BK7"),
    Input("flint", "glass", "N-SF5"),
), build_achromat, ("sec:Achromat",)))

_TELESCOPE = (
    Input("magnification", "number", 5.0, "", minimum=1.01),
    Input("objective_f", "number", 200.0, "mm", positive=True),
    Input("diameter", "number", 30.0, "mm", positive=True),
    Input("field_angle", "number", 1.0, "°", minimum=0.0, maximum=20.0),
    Input("lenses", "choice", "ideal", choices=("ideal", "real")),
)
_task(Task("kepler", _TELESCOPE, build_kepler, ("sec:Fernrohr",)))
_task(Task("galilean", _TELESCOPE, build_galilean, ("sec:Fernrohr",)))

_task(Task("magnifier", (
    Input("spec", "choice", "magnification",
          choices=("magnification", "focal_length")),
    Input("magnification", "number", 10.0, "", minimum=1.01,
          visible=("spec", "magnification")),
    Input("focal_length", "number", 25.0, "mm", positive=True,
          visible=("spec", "focal_length")),
    Input("object_height", "number", 2.0, "mm", positive=True),
    Input("eye_pupil", "number", 3.0, "mm", positive=True),
    Input("eye_distance", "number", 15.0, "mm", positive=True),
    Input("glass", "glass", "N-BK7"),
), build_magnifier, ("sec:Geraete",), fold=False))

_task(Task("newton", (
    Input("diameter", "number", 150.0, "mm", positive=True),
    Input("aperture", "choice", "f_number",
          choices=("f_number", "focal_length")),
    Input("f_number", "number", 5.0, "", minimum=2.0,
          visible=("aperture", "f_number")),
    Input("focal_length", "number", 750.0, "mm", positive=True,
          visible=("aperture", "focal_length")),
    Input("secondary_distance", "number", 600.0, "mm", positive=True),
    Input("field_angles", "numbers", (0.0, 0.25, 0.5), "°", minimum=-5.0,
          maximum=5.0),
), build_newton, ("sec:Fernrohr",), fold=False))


# ---------------------------------------------------------------------------
# Prüfen und Bauen
# ---------------------------------------------------------------------------
def parse_numbers(text) -> tuple:
    """„0; 2,5; 5“ → (0.0, 2.5, 5.0); Semikolon trennt (das Komma ist
    Dezimalzeichen)."""
    from ..i18n import parse_number
    if isinstance(text, (list, tuple)):
        return tuple(float(x) for x in text)
    parts = [p for p in str(text).replace("|", ";").split(";")
             if p.strip()]
    return tuple(parse_number(p) for p in parts)


def normalize(task: Task, values: dict) -> dict:
    """Vorgaben ergänzen und Zahlen aus Text lesen (Komma oder Punkt)."""
    from ..i18n import parse_number
    out = task.defaults()
    out.update({k: v for k, v in values.items() if v is not None})
    for inp in task.all_inputs():
        v = out[inp.key]
        if inp.kind == "number" and isinstance(v, str):
            out[inp.key] = parse_number(v)
        elif inp.kind == "numbers":
            out[inp.key] = parse_numbers(v)
        elif inp.kind == "bool":
            out[inp.key] = bool(v)
    return out


def validate(task: Task, values: dict) -> list[Msg]:
    """Eingaben prüfen; Liste der Meldungen (leer = in Ordnung)."""
    errs: list[Msg] = []
    try:
        v = normalize(task, values)
    except ValueError as e:
        return [Msg("assistant.error.input", text=str(e))]
    sources = light_sources()
    for inp in task.all_inputs():
        if not task.visible(inp, v):
            continue
        x = v[inp.key]
        name = inp.label
        if inp.kind == "number":
            if not math.isfinite(x) or (inp.positive and x <= 0):
                errs.append(Msg("assistant.error.positive", name=name))
            elif inp.minimum is not None and x < inp.minimum:
                errs.append(Msg("assistant.error.minimum", name=name,
                                limit=inp.minimum, unit=inp.unit))
            elif inp.maximum is not None and x > inp.maximum:
                errs.append(Msg("assistant.error.maximum", name=name,
                                limit=inp.maximum, unit=inp.unit))
        elif inp.kind == "numbers":
            if not 1 <= len(x) <= 3:
                errs.append(Msg("assistant.error.count", name=name))
            for a in x:
                if (inp.minimum is not None and a < inp.minimum) or \
                        (inp.maximum is not None and a > inp.maximum):
                    errs.append(Msg("assistant.error.range", name=name,
                                    lo=inp.minimum, hi=inp.maximum,
                                    unit=inp.unit))
                    break
        elif inp.kind == "choice" and x not in inp.choices:
            errs.append(Msg("assistant.error.choice", name=name))
        elif inp.kind == "glass":
            try:
                find_glass(str(x), ["SCHOTT"])
            except KeyError:
                errs.append(Msg("assistant.error.glass", glass=str(x)))
        elif inp.kind == "source" and x not in sources:
            errs.append(Msg("assistant.error.choice", name=name))
    return errs


def build(task_id: str, values: dict | None = None) -> LensDocument:
    """Startsystem der Aufgabe aus den Eingaben bauen.

    Raises ValueError mit übersetzter Meldung, wenn Eingaben nicht passen."""
    task = TASKS[task_id]
    values = values or {}
    errs = validate(task, values)
    if errs:
        raise ValueError(" ".join(errs))
    v = normalize(task, values)
    doc = task.builder(v, task)
    if doc.read_only:
        # Demo: der Assistent legt keine größeren Systeme an
        raise ValueError(Msg("demo.limit", n=max_surfaces()))
    if task.fold and v.get("fold"):
        _fold(doc, float(v["fold_angle"]), float(v["fold_distance"]))
    doc.clear_history()
    doc.assistant = {"task": task_id, "inputs": _plain(v)}
    return doc


def _plain(v: dict) -> dict:
    """Eingaben JSON-tauglich (Tupel → Listen)."""
    return {k: (list(x) if isinstance(x, tuple) else x) for k, x in v.items()}


__all__ = ["FOLD_INPUTS", "Input", "TASKS", "Task", "build", "cardinal",
           "light_sources", "normalize", "parse_numbers", "source_name",
           "validate", "wavelengths_of"]
