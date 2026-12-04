"""Dokumentmodell des moptics Designer (ohne Qt).

Ein :class:`LensDocument` beschreibt ein System so, wie es im
Linsendaten-Editor steht: Systemdaten und Flächenzeilen. Zeile 0 ist das
Objekt (OBJ), die letzte Zeile das Bild (IMA). Jede Zeile hat eine stabile
ID (``"s0"``, ``"s1"``, …), die beim Einfügen und Löschen erhalten bleibt
und nie wiederverwendet wird; Pickups und die Blende beziehen sich darauf.

Jeder Zahlenwert ist eine :class:`Cell` mit Wert und optionaler Lösung
(:class:`Variable`, :class:`MarginalHeight`, :class:`Pickup`,
:class:`FNumber`, :class:`EdgeThickness`). Das Dokument wird nur über
seine Methoden geändert; jede Änderung ist ein Befehl auf dem
Rückgängig-Stapel (:meth:`undo`, :meth:`redo`, :meth:`group`).

Geometrie wie Zemax: Flächentyp ``COORDBRK`` (Coordinate Break) mit den
Spalten Decenter X/Y, Tilt X/Y/Z (Grad) und Reihenfolge ``order``; Glas
``MIRROR`` für Spiegel (Dicken dahinter mit umgekehrtem Vorzeichen); je
Fläche wahlweise Tilt/Decenter vor und nach der Fläche
(:class:`SurfaceTilt`, Reiter Tilt/Decenter im Flächendialog).
"""

from __future__ import annotations

import copy
import math
from contextlib import contextmanager
from dataclasses import dataclass, field

from .. import _profil
from . import i18n
from .i18n import Msg

# Parameter des Coordinate Break (Zemax Par 1 … 5; Par 6 = order)
CB_COLUMNS = ("decenter_x", "decenter_y", "tilt_x", "tilt_y", "tilt_z")
CB_TEXT = {"decenter_x": "Decenter X", "decenter_y": "Decenter Y",
           "tilt_x": "Tilt X", "tilt_y": "Tilt Y", "tilt_z": "Tilt Z"}

# Parameter des Beugungsgitters (Zemax „Diffraction Grating“: Par 1 =
# Linien pro µm T, Par 2 = Beugungsordnung M) und der ABCD-Fläche (Zemax
# „ABCD“: Par 1 … 8 = Ax, Bx, Cx, Dx, Ay, By, Cy, Dy), Kern K9a
GRATING_COLUMNS = ("lines_per_um", "grating_order")
ABCD_COLUMNS = ("abcd_ax", "abcd_bx", "abcd_cx", "abcd_dx",
                "abcd_ay", "abcd_by", "abcd_cy", "abcd_dy")
KIND_COLUMNS = {"GRATING": GRATING_COLUMNS, "ABCD": ABCD_COLUMNS}

# Spalten mit Zahlenwerten und die Lösungen, die sie erlauben
NUMERIC_COLUMNS = ("radius", "thickness", "conic", "focal_length",
                   *CB_COLUMNS, *GRATING_COLUMNS, *ABCD_COLUMNS)
ALLOWED_SOLVES = {
    "radius": ("V", "P", "F"),
    "thickness": ("V", "M", "P", "E"),
    "conic": ("V", "P"),
    "focal_length": ("V", "P"),
    "glass": ("P",),
    **{c: ("V", "P") for c in CB_COLUMNS},
    **{c: ("V", "P") for c in GRATING_COLUMNS},
    **{c: ("V", "P") for c in ABCD_COLUMNS},
}
MIRROR = "MIRROR"
AFTER_MODES = ("EXPLICIT", "PICKUP", "REVERSE")

APERTURE_TYPES = ("EPD", "FLOAT", "FNUM", "NA")
FIELD_TYPES = ("ANGLE", "HEIGHT")
RAY_AIMING = ("OFF", "CHIEF")
SURFACE_KINDS = ("STANDARD", "PARAXIAL", "COORDBRK", "GRATING", "ABCD")
# Flächenarten mit Radius und Konik wie Standard (Gitter auf Konik)
CONIC_KINDS = ("STANDARD", "GRATING")

WL_F, WL_D, WL_C = 0.4861327, 0.5875618, 0.6562725


def max_surfaces() -> int | None:
    """Höchstzahl der Flächen (Zeilen ohne OBJ und IMA, Coordinate Breaks
    zählen mit) oder None ohne Grenze. Nur die öffentliche Demo
    (``moptics._profil.PROFIL == "demo"``) hat eine Grenze."""
    if _profil.PROFIL == "demo":
        return int(_profil.DEMO_MAX_SURFACES)
    return None


def max_rays() -> int | None:
    """Höchstzahl der Strahlen je Feld und Wellenlänge oder None. Die
    Grenze steckt im Demo-Kern (``_kern.MAX_RAYS``); die Oberfläche
    richtet ihre Strahlzahlen danach, damit der Kern nicht ablehnt."""
    if _profil.PROFIL != "demo":
        return None
    from .. import kern
    m = getattr(kern._kern, "MAX_RAYS", None) if kern._kern else None
    return int(m) if m else int(_profil.DEMO_MAX_RAYS)


def optimization_available() -> bool:
    """Optimierung (lokal und global) gibt es in der Demo nicht."""
    return _profil.PROFIL != "demo"


# ---------------------------------------------------------------------------
# Lösungen
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Variable:
    """Zelle ist Variable der Optimierung (Zemax „V“)."""

    code = "V"


@dataclass(frozen=True)
class MarginalHeight:
    """Dicke so, dass der paraxiale Randstrahl die nächste Fläche in der
    Höhe ``height`` (mm) trifft (Zemax „M“). height = 0: paraxialer Fokus."""

    height: float = 0.0
    code = "M"


@dataclass(frozen=True)
class Pickup:
    """Wert von einer früheren Zeile übernehmen (Zemax „P“).

    Radius: Krümmung c = scale · c_Quelle + offset (1/mm). Übrige Zahlen:
    Wert = scale · Wert_Quelle + offset. Glas: gleiches Glas.
    """

    source: str
    scale: float = 1.0
    offset: float = 0.0
    code = "P"


@dataclass(frozen=True)
class FNumber:
    """Radius so, dass der Randstrahl dahinter die Blendenzahl ``value``
    ergibt (Zemax „F“): Steigung des paraxialen Randstrahls hinter der
    Fläche u′ = −1/(2·value). Braucht den Maßstab des Randstrahls (Fläche
    hinter der Blende oder Aperturtyp EPD bei unendlichem Objekt)."""

    value: float
    code = "F"


@dataclass(frozen=True)
class EdgeThickness:
    """Dicke so, dass die Randdicke in der Höhe ``height`` den Wert
    ``value`` hat (Zemax „E“): t = value − z(h) + z_nächste(h).
    height = 0: größerer der beiden festen Halbdurchmesser (U)."""

    value: float
    height: float = 0.0
    code = "E"


Solve = Variable | MarginalHeight | Pickup | FNumber | EdgeThickness


@dataclass
class Cell:
    """Wert einer Tabellenzelle mit optionaler Lösung.

    Bei einer Zelle mit Lösung ist ``value`` der zuletzt aufgelöste Wert.
    """

    value: float | str
    solve: Solve | None = None


# ---------------------------------------------------------------------------
# Tilt/Decenter
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TiltDecenter:
    """Eine Koordinatentransformation wie im Coordinate Break.

    ``order`` 0: erst Decenter X/Y, dann Tilt um x, neues y, neues z.
    ``order`` 1: erst Tilt um z, neues y, neues x, dann Decenter. Winkel in
    Grad, rechtshändig um die positiven Achsen.
    """

    decenter_x: float = 0.0
    decenter_y: float = 0.0
    tilt_x: float = 0.0
    tilt_y: float = 0.0
    tilt_z: float = 0.0
    order: int = 0

    @property
    def is_zero(self) -> bool:
        return not any((self.decenter_x, self.decenter_y, self.tilt_x,
                        self.tilt_y, self.tilt_z))

    def reversed(self) -> "TiltDecenter":
        """Die Umkehrung: alle Werte negativ, Reihenfolge getauscht."""
        return TiltDecenter(-self.decenter_x, -self.decenter_y,
                            -self.tilt_x, -self.tilt_y, -self.tilt_z,
                            0 if self.order else 1)


@dataclass(frozen=True)
class SurfaceTilt:
    """Reiter Tilt/Decenter einer Fläche (nicht bei COORDBRK).

    ``before`` wirkt vor der Fläche, ``after`` danach. ``after_mode``:
    ``EXPLICIT`` (Werte ``after``), ``PICKUP`` (gleich ``before`` der
    Fläche ``after_source``), ``REVERSE`` (Umkehrung davon);
    ``after_source`` None = diese Fläche.
    """

    before: TiltDecenter = TiltDecenter()
    after: TiltDecenter = TiltDecenter()
    after_mode: str = "EXPLICIT"
    after_source: str | None = None

    @property
    def is_zero(self) -> bool:
        return (self.before.is_zero and self.after_mode == "EXPLICIT"
                and self.after.is_zero)


# ---------------------------------------------------------------------------
# Zeilen und Systemdaten
# ---------------------------------------------------------------------------
@dataclass
class SurfaceRow:
    """Eine Zeile des Linsendaten-Editors."""

    id: str
    kind: str = "STANDARD"
    comment: str = ""
    radius: Cell = field(default_factory=lambda: Cell(math.inf))
    thickness: Cell = field(default_factory=lambda: Cell(0.0))
    glass: Cell = field(default_factory=lambda: Cell(""))
    semi_diameter: float | None = None      # None = automatisch, sonst „U“
    conic: Cell = field(default_factory=lambda: Cell(0.0))
    focal_length: Cell = field(default_factory=lambda: Cell(100.0))
    is_stop: bool = False
    decenter_x: Cell = field(default_factory=lambda: Cell(0.0))
    decenter_y: Cell = field(default_factory=lambda: Cell(0.0))
    tilt_x: Cell = field(default_factory=lambda: Cell(0.0))
    tilt_y: Cell = field(default_factory=lambda: Cell(0.0))
    tilt_z: Cell = field(default_factory=lambda: Cell(0.0))
    order: int = 0                          # nur COORDBRK
    tilt: SurfaceTilt | None = None         # nur STANDARD/PARAXIAL
    aperture: object = None                 # aperture.SurfaceAperture
    # nur GRATING: Linien pro µm, Ordnung M (Zemax Par 1, 2)
    lines_per_um: Cell = field(default_factory=lambda: Cell(0.0))
    grating_order: Cell = field(default_factory=lambda: Cell(1.0))
    # nur ABCD: Matrix je Richtung in Zemax-Schreibweise (x, ω), ω Steigung
    abcd_ax: Cell = field(default_factory=lambda: Cell(1.0))
    abcd_bx: Cell = field(default_factory=lambda: Cell(0.0))
    abcd_cx: Cell = field(default_factory=lambda: Cell(0.0))
    abcd_dx: Cell = field(default_factory=lambda: Cell(1.0))
    abcd_ay: Cell = field(default_factory=lambda: Cell(1.0))
    abcd_by: Cell = field(default_factory=lambda: Cell(0.0))
    abcd_cy: Cell = field(default_factory=lambda: Cell(0.0))
    abcd_dy: Cell = field(default_factory=lambda: Cell(1.0))

    @property
    def is_mirror(self) -> bool:
        return (self.kind in CONIC_KINDS and isinstance(self.glass.value, str)
                and self.glass.value.upper() == MIRROR
                and self.glass.solve is None)

    def cell(self, column: str) -> Cell:
        if column not in ALLOWED_SOLVES:
            raise KeyError(Msg("document.unknown_column",
                               column=repr(column)))
        return getattr(self, column)


@dataclass
class SystemData:
    """Systemdaten (Zemax „System Explorer“)."""

    aperture_type: str = "EPD"
    aperture_value: float = 10.0
    field_type: str = "ANGLE"
    fields: list = field(default_factory=lambda: [(0.0, 1.0)])
    wavelengths: list = field(default_factory=lambda: [(WL_D, 1.0)])
    primary: int = 0
    catalogs: list = field(default_factory=lambda: ["SCHOTT"])
    ray_aiming: str = "OFF"
    afocal: bool = False
    sd_margin: float = 0.0
    object_reference: float = 10.0

    def validate(self) -> None:
        if self.aperture_type not in APERTURE_TYPES:
            raise ValueError(Msg("document.aperture_type_unknown",
                                 value=repr(self.aperture_type),
                                 allowed=", ".join(APERTURE_TYPES)))
        if self.field_type not in FIELD_TYPES:
            raise ValueError(Msg("document.field_type_unknown",
                                 value=repr(self.field_type)))
        if self.ray_aiming not in RAY_AIMING:
            raise ValueError(Msg("document.ray_aiming_unknown",
                                 value=repr(self.ray_aiming)))
        if not 1 <= len(self.fields) <= 12:
            raise ValueError(Msg("document.fields_count"))
        if not 1 <= len(self.wavelengths) <= 12:
            raise ValueError(Msg("document.wavelengths_count"))
        if not 0 <= self.primary < len(self.wavelengths):
            raise ValueError(Msg("document.primary_out_of_range"))
        if self.object_reference <= 0:
            raise ValueError(Msg("document.reference_positive"))

    @property
    def wavelength_values(self) -> list[float]:
        return [float(w) for w, _ in self.wavelengths]

    @property
    def primary_wavelength(self) -> float:
        return float(self.wavelengths[self.primary][0])


# ---------------------------------------------------------------------------
# Rückgängig
# ---------------------------------------------------------------------------
@dataclass
class Command:
    """Ein Schritt auf dem Rückgängig-Stapel (Zustand vorher und nachher)."""

    label: str
    before: dict
    after: dict


class LensDocument:
    """Ein optisches System wie im Linsendaten-Editor."""

    def __init__(self, title: str = "Neues System",
                 system: SystemData | None = None,
                 rows: list[SurfaceRow] | None = None, notes: str = "",
                 next_id: int | None = None):
        self.title = title
        self.notes = notes
        self.system = system if system is not None else SystemData()
        if rows is None:
            rows = [SurfaceRow("s0", thickness=Cell(math.inf)),
                    SurfaceRow("s1", is_stop=True),
                    SurfaceRow("s2")]
        self.rows: list[SurfaceRow] = rows
        if next_id is None:
            next_id = 1 + max((_id_number(r.id) for r in rows), default=-1)
        self._next_id = next_id
        # Eingaben des Assistenten {"task": …, "inputs": {…}} oder None
        # (GUI_KONZEPT B.15.10 Nr. 8); sprachneutral gespeichert
        self.assistant: dict | None = None
        self.revision = 0
        self._undo: list[Command] = []
        self._redo: list[Command] = []
        self._group_depth = 0
        self._group_before: dict | None = None
        self._group_label = ""
        self.check()
        # Demo: Systeme mit mehr Flächen als erlaubt (mitgelieferte große
        # Beispiele, fremde Dateien) lassen sich rechnen, aber nicht ändern
        lim = max_surfaces()
        self.read_only = lim is not None and self.surface_count > lim

    # --- Abfragen ----------------------------------------------------------
    def __len__(self) -> int:
        return len(self.rows)

    @property
    def surface_count(self) -> int:
        """Flächen ohne OBJ und IMA (Coordinate Breaks zählen mit)."""
        return max(len(self.rows) - 2, 0)

    @property
    def can_add_surface(self) -> bool:
        """Darf noch eine Fläche dazukommen (Grenze der Demo)?"""
        lim = max_surfaces()
        return lim is None or (not self.read_only
                               and self.surface_count < lim)

    def read_only_message(self) -> Msg:
        return Msg("demo.read_only", count=self.surface_count,
                   n=max_surfaces() or 0)

    def _check_editable(self) -> None:
        if getattr(self, "read_only", False):
            raise ValueError(self.read_only_message())

    def _check_limit(self) -> None:
        lim = max_surfaces()
        if lim is not None and self.surface_count > lim:
            raise ValueError(Msg("demo.limit", n=lim))

    def index_of(self, row_id: str) -> int:
        for i, r in enumerate(self.rows):
            if r.id == row_id:
                return i
        raise KeyError(Msg("document.no_row_id", id=repr(row_id)))

    def row(self, ref: str | int) -> SurfaceRow:
        """Zeile über ID oder Position."""
        if isinstance(ref, int):
            return self.rows[ref]
        return self.rows[self.index_of(ref)]

    @property
    def stop_index(self) -> int:
        for i, r in enumerate(self.rows):
            if r.is_stop:
                return i
        raise ValueError(Msg("document.no_stop"))

    @property
    def object_infinite(self) -> bool:
        return math.isinf(float(self.rows[0].thickness.value))

    def label(self, ref: str | int) -> str:
        """Zeilenkopf wie im Editor: OBJ, 1, 2, STO, …, IMA."""
        i = ref if isinstance(ref, int) else self.index_of(ref)
        if i == 0:
            return "OBJ"
        if i == len(self.rows) - 1:
            return "IMA"
        if self.rows[i].is_stop:
            return "STO"
        return str(i)

    def references_to(self, row_id: str) -> list[tuple[str, str]]:
        """(Zeilen-ID, Spalte) aller Pickups, die auf ``row_id`` zeigen."""
        out = []
        for r in self.rows:
            for col in ALLOWED_SOLVES:
                s = r.cell(col).solve
                if isinstance(s, Pickup) and s.source == row_id:
                    out.append((r.id, col))
        return out

    def variables(self) -> list[tuple[str, str]]:
        """(Zeilen-ID, Spalte) aller Zellen mit Lösung V."""
        return [(r.id, col) for r in self.rows for col in NUMERIC_COLUMNS
                if isinstance(r.cell(col).solve, Variable)]

    def check(self) -> None:
        """Struktur prüfen: OBJ, IMA, genau eine Blende, eindeutige IDs."""
        if len(self.rows) < 2:
            raise ValueError(Msg("document.need_obj_ima"))
        ids = [r.id for r in self.rows]
        if len(set(ids)) != len(ids):
            raise ValueError(Msg("document.ids_not_unique"))
        stops = [i for i, r in enumerate(self.rows) if r.is_stop]
        if len(stops) != 1:
            raise ValueError(Msg("document.one_stop"))
        if len(self.rows) > 2 and stops[0] in (0, len(self.rows) - 1):
            raise ValueError(Msg("document.obj_ima_stop"))
        last = len(self.rows) - 1
        for i, r in enumerate(self.rows):
            if r.kind not in SURFACE_KINDS:
                raise ValueError(Msg("document.kind_unknown",
                                     kind=repr(r.kind)))
            if r.kind == "COORDBRK":
                if i in (0, last):
                    raise ValueError(Msg("document.cb_obj_ima"))
                if r.is_stop:
                    raise ValueError(Msg("document.cb_stop"))
                if r.glass.value or r.glass.solve is not None:
                    raise ValueError(Msg("document.cb_glass"))
                if r.tilt is not None:
                    raise ValueError(Msg("document.cb_tilt_tab"))
            if r.order not in (0, 1):
                raise ValueError(Msg("document.order_value"))
            g = r.glass.value
            if isinstance(g, str) and g.upper() == MIRROR:
                if i in (0, last):
                    raise ValueError(Msg("document.mirror_obj_ima"))
                if r.kind not in CONIC_KINDS:
                    raise ValueError(Msg("document.mirror_standard"))
            t = r.tilt
            if t is not None and t.after_mode not in AFTER_MODES:
                raise ValueError(Msg("document.after_mode_unknown",
                                     mode=repr(t.after_mode)))
            if t is not None and i == 0:
                raise ValueError(Msg("document.obj_tilt"))
        self.system.validate()

    # --- Rückgängig/Wiederholen -------------------------------------------
    def _state(self) -> dict:
        return copy.deepcopy({"title": self.title, "notes": self.notes,
                              "system": self.system, "rows": self.rows,
                              "next_id": self._next_id,
                              "assistant": self.assistant})

    def _restore(self, state: dict) -> None:
        state = copy.deepcopy(state)
        self.title = state["title"]
        self.notes = state["notes"]
        self.system = state["system"]
        self.rows = state["rows"]
        self._next_id = state["next_id"]
        self.assistant = state.get("assistant")
        self.revision += 1

    def _change(self, label: str | Msg, fn) -> object:
        """Änderung ausführen, prüfen und als Befehl ablegen."""
        self._check_editable()
        before = self._state()
        try:
            result = fn()
            self.check()
            self._check_limit()
        except Exception:
            self._restore(before)
            self.revision -= 1
            raise
        self.revision += 1
        if self._group_depth == 0:
            self._undo.append(Command(label, before, self._state()))
            self._redo.clear()
        return result

    # --- Live-Änderung (Schieberegler) ------------------------------------
    def begin_live(self) -> None:
        """Beginn einer Live-Änderung: Werte ändern sich mit jeder Bewegung,
        auf den Rückgängig-Stapel kommt erst :meth:`end_live` einen Schritt.
        """
        self._check_editable()
        self._live_before = self._state()

    def set_value_live(self, row: str | int, column: str, value) -> None:
        """Wert ohne Rückgängig-Eintrag setzen (zwischen begin_live und
        end_live); die Revision steigt, damit neu gerechnet wird."""
        if getattr(self, "_live_before", None) is None:
            raise RuntimeError("set_value_live ohne begin_live.")
        self._check_editable()
        r = self.row(row)
        value = _parse_value(column, value)
        c = r.cell(column)
        old = c.value
        c.value = value
        try:
            self.check()
        except Exception:
            c.value = old
            raise
        self.revision += 1

    def end_live(self, label: str | Msg, keep: bool = True) -> None:
        """Live-Änderung abschließen (ein Rückgängig-Schritt) oder mit
        ``keep=False`` verwerfen."""
        before = getattr(self, "_live_before", None)
        self._live_before = None
        if before is None:
            return
        if not keep:
            self._restore(before)
            return
        after = self._state()
        if after != before:
            self._undo.append(Command(label, before, after))
            self._redo.clear()

    @contextmanager
    def group(self, label: str | Msg):
        """Mehrere Änderungen als einen Rückgängig-Schritt bündeln."""
        self._check_editable()
        if self._group_depth == 0:
            self._group_before = self._state()
            self._group_label = label
        self._group_depth += 1
        try:
            yield self
        except Exception:
            self._group_depth -= 1
            if self._group_depth == 0:
                self._restore(self._group_before)
                self._group_before = None
            raise
        self._group_depth -= 1
        if self._group_depth == 0:
            after = self._state()
            if after != self._group_before:
                self._undo.append(Command(self._group_label,
                                          self._group_before, after))
                self._redo.clear()
            self._group_before = None

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_label(self) -> str | None:
        return self._undo[-1].label if self._undo else None

    @property
    def redo_label(self) -> str | None:
        return self._redo[-1].label if self._redo else None

    def undo(self) -> str:
        """Letzten Befehl zurücknehmen; liefert seine Bezeichnung."""
        if not self._undo:
            raise IndexError(Msg("document.nothing_to_undo"))
        self._check_editable()
        cmd = self._undo.pop()
        self._restore(cmd.before)
        self._redo.append(cmd)
        return cmd.label

    def redo(self) -> str:
        if not self._redo:
            raise IndexError(Msg("document.nothing_to_redo"))
        self._check_editable()
        cmd = self._redo.pop()
        self._restore(cmd.after)
        self._undo.append(cmd)
        return cmd.label

    def clear_history(self) -> None:
        self._undo.clear()
        self._redo.clear()

    # --- Befehle -----------------------------------------------------------
    def set_value(self, row: str | int, column: str, value) -> None:
        """Zahl oder Glasname setzen. Eine Lösung außer V wird entfernt
        (wie Zemax: Eintippen eines Werts hebt M und P auf)."""
        r = self.row(row)
        value = _parse_value(column, value)
        if column == "thickness" and math.isinf(value) and r is not self.rows[0]:
            raise ValueError(Msg("document.infinite_thickness"))
        if column == "focal_length" and value == 0:
            raise ValueError(Msg("document.focal_zero"))

        def fn():
            c = r.cell(column)
            c.value = value
            if c.solve is not None and not isinstance(c.solve, Variable):
                c.solve = None
        self._change(Msg("document.undo.set_value", column=column,
                         row=self.label(r.id)), fn)

    def set_solve(self, row: str | int, column: str,
                  solve: Solve | None) -> None:
        """Lösung einer Zelle setzen oder entfernen (None)."""
        r = self.row(row)
        if solve is not None:
            if solve.code not in ALLOWED_SOLVES[column]:
                raise ValueError(Msg("document.solve_not_allowed",
                                     code=solve.code, column=column))
            if isinstance(solve, Pickup):
                src = self.index_of(solve.source)
                if src >= self.index_of(r.id):
                    raise ValueError(Msg("document.pickup_order"))
            if isinstance(solve, MarginalHeight) and r is self.rows[-1]:
                raise ValueError(Msg("document.m_on_image"))
            if isinstance(solve, MarginalHeight) and r is self.rows[0]:
                raise ValueError(Msg("document.m_on_object"))

        def fn():
            r.cell(column).solve = solve
        self._change(Msg("document.undo.set_solve", column=column,
                         row=self.label(r.id)), fn)

    def toggle_variable(self, row: str | int, column: str) -> bool:
        """Variable an/aus (Taste F8); liefert den neuen Zustand."""
        on = not isinstance(self.row(row).cell(column).solve, Variable)
        self.set_solve(row, column, Variable() if on else None)
        return on

    def set_comment(self, row: str | int, text: str) -> None:
        r = self.row(row)
        self._change(Msg("document.undo.comment", row=self.label(r.id)),
                     lambda: setattr(r, "comment", str(text)))

    def set_kind(self, row: str | int, kind: str) -> None:
        r = self.row(row)
        if kind not in SURFACE_KINDS:
            raise ValueError(Msg("document.kind_unknown", kind=repr(kind)))

        def fn():
            r.kind = kind
            if kind == "COORDBRK":          # wie Zemax: kein Glas, kein Tab
                r.glass = Cell("")
                r.tilt = None
        self._change(Msg("document.undo.kind", row=self.label(r.id)), fn)

    def set_order(self, row: str | int, order: int) -> None:
        """Reihenfolge eines Coordinate Break: 0 Decenter→Tilt,
        1 Tilt→Decenter."""
        r = self.row(row)
        self._change(Msg("document.undo.order", row=self.label(r.id)),
                     lambda: setattr(r, "order", int(order)))

    def set_tilt(self, row: str | int, tilt: SurfaceTilt | None) -> None:
        """Reiter Tilt/Decenter setzen (None oder alles 0: entfernen)."""
        r = self.row(row)
        if tilt is not None and tilt.is_zero:
            tilt = None
        if tilt is not None and tilt.after_source is not None:
            if self.index_of(tilt.after_source) > self.index_of(r.id):
                raise ValueError(Msg("document.tilt_pickup_order"))
        self._change(Msg("document.undo.tilt", row=self.label(r.id)),
                     lambda: setattr(r, "tilt", tilt))

    def set_aperture(self, row: str | int, aperture) -> None:
        """Flächenapertur setzen (:class:`~.aperture.SurfaceAperture`)
        oder entfernen (None)."""
        r = self.row(row)
        if aperture is not None:
            aperture.validate()
        self._change(Msg("aperture.undo", row=self.label(r.id)),
                     lambda: setattr(r, "aperture", aperture))

    def set_semi_diameter(self, row: str | int, value: float | None) -> None:
        """Halbdurchmesser vom Nutzer setzen (U) oder automatisch (None)."""
        r = self.row(row)
        if value is not None:
            value = _parse_number(value)
            if not (math.isfinite(value) and value > 0):
                raise ValueError(Msg("document.sd_positive"))
        self._change(Msg("document.undo.semi_diameter",
                         row=self.label(r.id)),
                     lambda: setattr(r, "semi_diameter", value))

    def set_stop(self, row: str | int) -> None:
        r = self.row(row)
        i = self.index_of(r.id)
        if i in (0, len(self.rows) - 1):
            raise ValueError(Msg("document.obj_ima_stop"))

        def fn():
            for x in self.rows:
                x.is_stop = x is r
        self._change(Msg("document.undo.stop", index=i), fn)

    def insert_row(self, index: int, **values) -> str:
        """Neue Zeile vor Position ``index`` einfügen (1 … len−1).

        ``values``: radius, thickness, glass, comment, kind, conic,
        focal_length, semi_diameter, decenter_x … tilt_z, order, tilt.
        Liefert die neue ID.
        """
        if not 1 <= index <= len(self.rows) - 1:
            raise ValueError(Msg("document.insert_range"))
        self._check_editable()
        if not self.can_add_surface:
            raise ValueError(Msg("demo.limit", n=max_surfaces()))
        new_id = f"s{self._next_id}"
        row = SurfaceRow(new_id)
        for k, v in values.items():
            if k in ALLOWED_SOLVES:
                row.cell(k).value = _parse_value(k, v)
            elif k == "semi_diameter":
                row.semi_diameter = None if v is None else _parse_number(v)
            elif k in ("comment", "kind", "order", "tilt"):
                setattr(row, k, v)
            else:
                raise KeyError(Msg("document.unknown_column",
                                   column=repr(k)))

        def fn():
            self.rows.insert(index, row)
            self._next_id += 1
        self._change(Msg("document.undo.insert_row", index=index), fn)
        return new_id

    def delete_row(self, row: str | int) -> None:
        """Zeile löschen. Liegt dort die Blende, wandert sie auf die Zeile,
        die nachrückt (bzw. die vorige, wenn IMA nachrückt). Pickups auf die
        gelöschte Zeile bleiben stehen und melden beim Auflösen einen Fehler
        (vorher mit :meth:`references_to` fragen)."""
        r = self.row(row)
        i = self.index_of(r.id)
        if i in (0, len(self.rows) - 1):
            raise ValueError(Msg("document.delete_obj_ima"))
        if len(self.rows) <= 3:
            raise ValueError(Msg("document.delete_min"))

        def fn():
            del self.rows[i]
            if r.is_stop:
                j = i if i < len(self.rows) - 1 else i - 1
                self.rows[j].is_stop = True
        self._change(Msg("document.undo.delete_row", index=i), fn)

    def set_system(self, **changes) -> None:
        """Systemdaten ändern, z. B. ``set_system(aperture_value=20)``."""
        for k in changes:
            if not hasattr(self.system, k):
                raise KeyError(Msg("document.unknown_system_key",
                                   name=repr(k)))

        def fn():
            for k, v in changes.items():
                setattr(self.system, k, copy.deepcopy(v))
        self._change(Msg("document.undo.system"), fn)

    def set_title(self, title: str) -> None:
        self._change(Msg("document.undo.title"),
                     lambda: setattr(self, "title", str(title)))

    def focus_paraxial(self) -> None:
        """Knopf „paraxial fokussieren“: Lösung M (Höhe 0) auf der Dicke
        vor IMA."""
        self.set_solve(len(self.rows) - 2, "thickness", MarginalHeight(0.0))

    def write_resolved(self, resolved) -> bool:
        """Aufgelöste Werte der Lösungen in die Zellen schreiben, ohne
        Rückgängig-Schritt (die Werte folgen aus den Eingaben). Liefert, ob
        sich etwas geändert hat."""
        changed = False
        for r in self.rows:
            vals = resolved.values.get(r.id)
            if vals is None:
                continue
            for col in ALLOWED_SOLVES:
                c = r.cell(col)
                if c.solve is None or isinstance(c.solve, Variable):
                    continue
                v = vals.get(col)
                if v is not None and v != c.value:
                    c.value = v
                    changed = True
        return changed


# ---------------------------------------------------------------------------
# Hilfen
# ---------------------------------------------------------------------------
def _id_number(row_id: str) -> int:
    try:
        return int(row_id.lstrip("s"))
    except ValueError:
        return -1


def _parse_number(value) -> float:
    """Zahl aus Eingabe: Komma und Punkt sind Dezimalzeichen, inf/Infinity/∞
    werden angenommen, „1.234,5“ ist ein Fehler (:func:`i18n.parse_number`).
    """
    return i18n.parse_number(value)


def _parse_value(column: str, value):
    if column == "glass":
        g = "" if value is None else str(value).strip()
        return MIRROR if g.upper() == MIRROR else g
    return _parse_number(value)
