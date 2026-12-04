"""Eigenes Dateiformat ``.mdesign`` (JSON, UTF-8, eingerückt).

Unendlich steht als Text ``"inf"``/``"-inf"`` (JSON kennt kein Infinity).
``schema_version`` ist die Version des Dateiformats, getrennt von der
Revision des Dokuments, die nicht gespeichert wird. Ebenso wenig der
Rückgängig-Stapel und die Anordnung der Fenster (die gehört in QSettings).

Coordinate Breaks, Spiegel und Tilt/Decenter (Dezember 2026) kommen ohne
neue Formatversion aus: die Spalten ``decenter_x`` … ``tilt_z``, ``order``
und ``tilt`` stehen nur in der Datei, wenn sie belegt sind; ältere Dateien
lesen sich unverändert. Ebenso die Flächenapertur ``aperture``
(:mod:`.aperture`).
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import fields as dc_fields

from .document import (
    ALLOWED_SOLVES, CB_COLUMNS, Cell, EdgeThickness, FNumber, LensDocument,
    MarginalHeight, Pickup, SurfaceRow, SurfaceTilt, SystemData, TiltDecenter,
    Variable,
)
from .document import ABCD_COLUMNS, GRATING_COLUMNS, KIND_COLUMNS
from .aperture import SurfaceAperture
from .i18n import Msg

FORMAT = "moptics-design"
SCHEMA_VERSION = 1
SUFFIX = ".mdesign"

KIND_OWN = (*GRATING_COLUMNS, *ABCD_COLUMNS)


# --- Zahlen ----------------------------------------------------------------
def _num_out(x):
    if isinstance(x, str):
        return x
    x = float(x)
    if math.isinf(x):
        return "inf" if x > 0 else "-inf"
    if math.isnan(x):
        return "nan"
    return x


def _num_in(x) -> float:
    if isinstance(x, str):
        s = x.strip().lower()
        if s in ("inf", "+inf", "infinity"):
            return math.inf
        if s in ("-inf", "-infinity"):
            return -math.inf
        if s == "nan":
            return math.nan
        raise ValueError(Msg("fileio.not_a_number", value=repr(x)))
    return float(x)


# --- Lösungen --------------------------------------------------------------
def _solve_out(s):
    if s is None:
        return None
    if isinstance(s, Variable):
        return {"type": "V"}
    if isinstance(s, MarginalHeight):
        return {"type": "M", "height": _num_out(s.height)}
    if isinstance(s, Pickup):
        return {"type": "P", "source": s.source, "scale": _num_out(s.scale),
                "offset": _num_out(s.offset)}
    if isinstance(s, FNumber):
        return {"type": "F", "value": _num_out(s.value)}
    if isinstance(s, EdgeThickness):
        return {"type": "E", "value": _num_out(s.value),
                "height": _num_out(s.height)}
    raise TypeError(Msg("fileio.unknown_solve", solve=repr(s)))


def _solve_in(d):
    if d is None:
        return None
    t = d.get("type")
    if t == "V":
        return Variable()
    if t == "M":
        return MarginalHeight(_num_in(d.get("height", 0.0)))
    if t == "P":
        return Pickup(str(d["source"]), _num_in(d.get("scale", 1.0)),
                      _num_in(d.get("offset", 0.0)))
    if t == "F":
        return FNumber(_num_in(d["value"]))
    if t == "E":
        return EdgeThickness(_num_in(d["value"]),
                             _num_in(d.get("height", 0.0)))
    raise ValueError(Msg("fileio.unknown_solve_in_file", type=repr(t)))


def _cell_out(c: Cell, column: str) -> dict:
    v = c.value if column == "glass" else _num_out(c.value)
    out = {"value": v}
    if c.solve is not None:
        out["solve"] = _solve_out(c.solve)
    return out


def _cell_in(d, column: str) -> Cell:
    if not isinstance(d, dict):
        d = {"value": d}
    v = d.get("value", "" if column == "glass" else 0.0)
    v = str(v) if column == "glass" else _num_in(v)
    return Cell(v, _solve_in(d.get("solve")))


# --- Tilt/Decenter ---------------------------------------------------------
_TD = ("decenter_x", "decenter_y", "tilt_x", "tilt_y", "tilt_z")


def _td_out(td: TiltDecenter) -> dict:
    d = {k: _num_out(getattr(td, k)) for k in _TD if getattr(td, k)}
    if td.order:
        d["order"] = td.order
    return d


def _td_in(d) -> TiltDecenter:
    d = d or {}
    return TiltDecenter(*(_num_in(d.get(k, 0.0)) for k in _TD),
                        int(d.get("order", 0)))


def _tilt_out(t: SurfaceTilt) -> dict:
    d = {"before": _td_out(t.before), "after_mode": t.after_mode}
    if t.after_mode == "EXPLICIT":
        d["after"] = _td_out(t.after)
    if t.after_source is not None:
        d["after_source"] = t.after_source
    return d


def _tilt_in(d) -> SurfaceTilt | None:
    if not d:
        return None
    return SurfaceTilt(_td_in(d.get("before")), _td_in(d.get("after")),
                       str(d.get("after_mode", "EXPLICIT")),
                       d.get("after_source"))


# --- Dokument --------------------------------------------------------------
def to_dict(doc: LensDocument) -> dict:
    sd = doc.system
    system = {}
    for f in dc_fields(SystemData):
        v = getattr(sd, f.name)
        if f.name in ("fields", "wavelengths"):
            v = [[_num_out(a), _num_out(b)] for a, b in v]
        elif isinstance(v, float):
            v = _num_out(v)
        system[f.name] = v
    rows = []
    for r in doc.rows:
        d = {"id": r.id, "kind": r.kind, "comment": r.comment}
        for col in ALLOWED_SOLVES:
            c = r.cell(col)
            if col in CB_COLUMNS and c.value == 0.0 and c.solve is None:
                continue
            if col in KIND_OWN and col not in KIND_COLUMNS.get(r.kind, ()):
                continue          # Gitter/ABCD nur bei ihrer Flächenart
            d[col] = _cell_out(c, col)
        if r.order:
            d["order"] = r.order
        if r.tilt is not None:
            d["tilt"] = _tilt_out(r.tilt)
        if r.aperture is not None:
            d["aperture"] = r.aperture.to_dict()
        d["semi_diameter"] = (None if r.semi_diameter is None
                              else _num_out(r.semi_diameter))
        d["is_stop"] = r.is_stop
        rows.append(d)
    out = {"format": FORMAT, "schema_version": SCHEMA_VERSION,
           "title": doc.title, "notes": doc.notes, "system": system,
           "rows": rows, "next_id": doc._next_id}
    if getattr(doc, "assistant", None):
        # Aufgabe und Eingaben des Assistenten (Schlüssel, keine Texte)
        out["assistant"] = _assistant_out(doc.assistant)
    return out


def _assistant_out(a: dict) -> dict:
    inputs = {}
    for k, v in a.get("inputs", {}).items():
        if isinstance(v, tuple):
            v = list(v)
        inputs[k] = v
    return {"task": a["task"], "inputs": inputs}


def from_dict(data: dict) -> LensDocument:
    if data.get("format") != FORMAT:
        raise ValueError(Msg("fileio.not_design_file"))
    ver = int(data.get("schema_version", 0))
    if ver > SCHEMA_VERSION:
        raise ValueError(Msg("fileio.newer_version", version=ver,
                             known=SCHEMA_VERSION))
    data = _upgrade(data, ver)
    sd = SystemData()
    for k, v in data.get("system", {}).items():
        if not hasattr(sd, k):
            continue                  # unbekannte Angaben neuerer Fassungen
        if k in ("fields", "wavelengths"):
            v = [(_num_in(a), _num_in(b)) for a, b in v]
        elif isinstance(getattr(sd, k), float):
            v = _num_in(v)
        setattr(sd, k, v)
    rows = []
    for d in data["rows"]:
        r = SurfaceRow(str(d["id"]), kind=d.get("kind", "STANDARD"),
                       comment=d.get("comment", ""),
                       is_stop=bool(d.get("is_stop", False)))
        for col in ALLOWED_SOLVES:
            if col in d:
                setattr(r, col, _cell_in(d[col], col))
        r.order = int(d.get("order", 0))
        r.tilt = _tilt_in(d.get("tilt"))
        r.aperture = SurfaceAperture.from_dict(d.get("aperture"))
        sdia = d.get("semi_diameter")
        r.semi_diameter = None if sdia is None else _num_in(sdia)
        rows.append(r)
    doc = LensDocument(data.get("title", ""), sd, rows,
                       data.get("notes", ""), data.get("next_id"))
    a = data.get("assistant")
    if isinstance(a, dict) and isinstance(a.get("task"), str):
        inputs = {}
        for k, v in dict(a.get("inputs", {})).items():
            inputs[k] = tuple(v) if isinstance(v, list) else v
        doc.assistant = {"task": a["task"], "inputs": inputs}
    return doc


def _upgrade(data: dict, ver: int) -> dict:
    """Ältere Formate umwandeln (bisher gibt es nur Version 1)."""
    return data


def dumps(doc: LensDocument) -> str:
    return json.dumps(to_dict(doc), ensure_ascii=False, indent=2,
                      allow_nan=False)


def loads(text: str) -> LensDocument:
    return from_dict(json.loads(text))


def save(doc: LensDocument, path: str | os.PathLike) -> None:
    """Als ``.mdesign`` schreiben. In der Demo nicht für Systeme mit mehr
    Flächen als erlaubt (:attr:`LensDocument.read_only`)."""
    if getattr(doc, "read_only", False):
        from .document import max_surfaces
        raise ValueError(Msg("demo.save", n=max_surfaces() or 0))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dumps(doc))
        f.write("\n")


def load(path: str | os.PathLike) -> LensDocument:
    with open(path, encoding="utf-8") as f:
        return loads(f.read())
