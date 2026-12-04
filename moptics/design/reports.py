"""Berichte (ohne Qt): Systemdaten-Bericht (Zemax „Prescription Data“) und
Plausibilitätsprüfung (Zemax „System Check“).

Beide arbeiten auf einem :class:`~moptics.design.analyses.AnalysisResult`
und geben Klartext zurück; die Oberfläche setzt ihn in HTML.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .document import (
    CB_COLUMNS, EdgeThickness, FNumber, MarginalHeight, Pickup,
    Variable,
)
from .i18n import Msg, fixed
from .solve import _sag

_APERTURE_KEYS = {
    "EPD": "reports.aperture.EPD",
    "FLOAT": "reports.aperture.FLOAT",
    "FNUM": "reports.aperture.FNUM",
    "NA": "reports.aperture.NA",
}
# Klartext je Aperturtyp (Msg in der Sprache beim Import; die Oberfläche
# setzt ihn mit ``i18n.render`` neu)
APERTURE_TEXT = {k: Msg(v) for k, v in _APERTURE_KEYS.items()}


def _num(v, digits=4, unit="") -> str:
    """Zahl mit ``digits`` Nachkommastellen in der Schreibweise der
    eingestellten Sprache (:func:`i18n.fixed`); „–“ für None und nan."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    if isinstance(v, str):
        return v
    return fixed(v, digits, unit)


def solve_text(s) -> str:
    """Kurztext einer Lösung für Bericht und Tooltip."""
    if s is None:
        return ""
    if isinstance(s, Variable):
        return "V"
    if isinstance(s, MarginalHeight):
        return f"M (h = {_num(s.height, 3)})"
    if isinstance(s, Pickup):
        return f"P ({s.source}, ×{_num(s.scale, 3)}, +{_num(s.offset, 3)})"
    if isinstance(s, FNumber):
        return f"F ({_num(s.value, 2)})"
    if isinstance(s, EdgeThickness):
        h = f", h = {_num(s.height, 2)}" if s.height else ""
        return f"E ({_num(s.value, 3)}{h})"
    return s.code


def prescription(result) -> dict:
    """Systemdaten und Flächentabelle einer Revision.

    Ergebnis: ``system`` Liste (Bezeichnung, Wert), ``surfaces`` Liste von
    Zeilen (Fläche, Kommentar, Typ, Radius/f′, Dicke, Glas, nd, νd,
    Halbdurchmesser, Konik, Lösungen).
    """
    m = result.model
    sd = m.doc_system
    c = m.characteristics
    unit = "mm" if sd.aperture_type in ("EPD",) else ""
    ap = Msg(_APERTURE_KEYS[sd.aperture_type])
    system = [
        (Msg("reports.label.aperture"), ap
         if sd.aperture_type == "FLOAT"
         else Msg("reports.aperture_value", text=ap,
                  value=_num(sd.aperture_value, 4, unit))),
        (Msg("reports.label.fields"), ", ".join(
            _num(y, 2, "°" if sd.field_type == "ANGLE" else "mm")
            for y, _ in sd.fields)),
        (Msg("reports.label.wavelengths"), ", ".join(
            Msg("reports.wavelength_primary" if i == sd.primary
                else "reports.wavelength", value=_num(w * 1000, 1))
            for i, (w, _) in enumerate(sd.wavelengths))),
        (Msg("reports.label.ray_aiming"), Msg(
            "reports.ray_aiming.chief" if sd.ray_aiming == "CHIEF"
            else "reports.ray_aiming.off")),
        (Msg("reports.label.catalogs"), ", ".join(sd.catalogs)),
    ]
    if c is not None:
        if c.afocal:
            system.append((Msg("reports.label.angular_magnification"),
                           _num(c.angular_magnification, 4)))
        else:
            system += [(Msg("reports.label.focal_length"),
                        _num(c.f_prime, 4, "mm")),
                       (Msg("reports.label.back_focal"),
                        _num(c.s_AF, 4, "mm")),
                       (Msg("reports.label.f_number"), _num(c.f_number, 3))]
        system += [(Msg("reports.label.entrance_pupil"),
                    _num(c.d_ep, 4, "mm")),
                   (Msg("reports.label.exit_pupil"),
                    _num(c.d_xp, 4, "mm"))]
    bl = build_length(m)
    if bl is not None:
        system.append((Msg("reports.label.build_length"),
                       _num(bl, 3, "mm")))

    sds = {}
    if result.layout is not None:
        sds = {s.index: s.sd for s in result.layout.surfaces}
    rows = []
    res_vals = m.resolved.values
    for i, r in enumerate(m.doc_rows):
        v = res_vals.get(r.id, {})
        mat = m.resolved.materials.get(r.id)
        nd = vd = None
        if mat is not None and r.glass.value:
            try:
                nd = float(mat.nd)
                vd = (nd - 1.0) / (float(mat.nF) - float(mat.nC))
            except Exception:  # noqa: BLE001
                pass
        par = r.kind == "PARAXIAL"
        cb = r.kind == "COORDBRK"
        rad = v.get("focal_length") if par else (
            None if cb else v.get("radius"))
        solves = [f"{col}: {solve_text(r.cell(col).solve)}"
                  for col in ("radius", "thickness", "conic", "focal_length",
                              "glass") + CB_COLUMNS
                  if r.cell(col).solve is not None
                  and (col != "focal_length" or par)
                  and (col != "radius" or not par)]
        rows.append(dict(
            label=(m.labels[i] if i < len(m.labels) else str(i)),
            comment=r.comment,
            kind=("Paraxial" if par else "Coord. Break" if cb
                  else "Standard"),
            radius=rad, thickness=v.get("thickness"),
            glass="–" if cb else (r.glass.value or ""),
            nd=None if r.is_mirror else nd,
            vd=None if r.is_mirror else vd,
            tilt=_tilt_text(m.resolved.tilts.get(r.id), cb),
            sd=None if cb else (r.semi_diameter if r.semi_diameter
                                is not None else sds.get(i)),
            sd_user=r.semi_diameter is not None,
            conic=None if cb else v.get("conic"),
            solves="; ".join(solves)))
    return {"system": system, "surfaces": rows,
            "vertices": global_vertices(result)}


def build_length(model) -> float | None:
    """Abstand Fläche 1 → Bild entlang der Achse; None bei Spiegeln oder
    Kippungen (dann ohne eindeutige Bedeutung) und ohne System."""
    if model.system is None or model.resolved.tilted or any(
            r.is_mirror for r in model.doc_rows):
        return None
    z = model.system.surface_z()
    return float(z[-1] - z[1])


def _td_text(td) -> str:
    parts = [f"{k} {_num(v, 4)}" for k, v in (
        ("dx", td.decenter_x), ("dy", td.decenter_y), ("αx", td.tilt_x),
        ("αy", td.tilt_y), ("αz", td.tilt_z)) if v != 0.0]
    if td.order:
        parts.append("Order 1")
    return ", ".join(parts)


def _tilt_text(tilts, cb: bool) -> str:
    """Kurztext der wirksamen Verkippung einer Zeile (leer ohne)."""
    if not tilts:
        return ""
    before, after = tilts
    if cb:
        return _td_text(before)
    out = []
    if not before.is_zero:
        out.append(Msg("reports.tilt_before", text=_td_text(before)))
    if not after.is_zero:
        out.append(Msg("reports.tilt_after", text=_td_text(after)))
    return "; ".join(out)


def global_vertices(result, reference: int = 1) -> list[dict] | None:
    """Zemax „Global Vertex“: Scheitel und Achsen jeder Zeile im System
    der Fläche ``reference``; None ohne Rechenmodell oder ohne Kippungen
    (dann liegen alle Scheitel auf der z-Achse)."""
    m = result.model
    if not m.ok or not m.resolved.tilted:
        return None
    from .geometry import frames
    out = []
    for i, f in enumerate(frames(m.doc_rows, m.resolved,
                                 reference=reference)):
        out.append(dict(
            label=m.labels[i] if i < len(m.labels) else str(i),
            o=tuple(float(x) for x in f.o),
            R=tuple(tuple(float(x) for x in row) for row in f.R)))
    return out


# ---------------------------------------------------------------------------
# Plausibilitätsprüfung
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Finding:
    level: str            # "Fehler", "Warnung", "Hinweis"
    text: str
    row: int | None = None


def system_check(result, min_edge: float = 0.5,
                 min_center: float = 0.5) -> list[Finding]:
    """Prüft das System auf typische Fehler: Meldungen des Modells, negative
    Abstände, zu dünne Linsenränder und Mitten, verlorene Strahlen, Blende
    im Bild, sehr große Winkel."""
    m = result.model
    out = [Finding(i.level, i.text) for i in result.issues]
    if not m.ok:
        return out
    rows = m.doc_rows
    vals = m.resolved.values
    sds = {}
    if result.layout is not None:
        sds = {s.index: s.sd for s in result.layout.surfaces}
    n = len(rows)
    for i in range(1, n - 1):
        r, nxt = rows[i], rows[i + 1]
        t = vals[r.id]["thickness"]
        lab = m.labels[i] if i < len(m.labels) else str(i)
        # Laufrichtung hinter der Fläche: Vorzeichen der Brechzahl
        # (indices[0] ist der Objektraum, indices[i + 1] hinter Zeile i)
        # (negativ nach einer ungeraden Zahl von Spiegeln)
        idx = m.resolved.indices
        sgn = -1.0 if i + 1 < len(idx) and idx[i + 1] < 0 else 1.0
        t_dir = t * sgn
        glass = r.glass.value and not r.is_mirror and r.kind != "COORDBRK"
        if r.kind == "COORDBRK" or (nxt.kind == "COORDBRK" and not glass):
            pass          # Rückwege zu Coordinate Breaks sind gewollt
        elif t_dir < 0 and glass:
            out.append(Finding("Fehler", Msg(
                "reports.check.negative_glass", surface=lab, t=float(t)), i))
        elif t_dir < 0:
            out.append(Finding("Hinweis", Msg(
                "reports.check.negative_air", surface=lab, t=float(t)), i))
        if glass and i + 1 < n - 1:
            if 0 <= t_dir < min_center:
                out.append(Finding("Warnung", Msg(
                    "reports.check.center_thin", surface=lab, t=float(t),
                    min=float(min_center)), i))
            h = min(sds.get(i, 0.0), sds.get(i + 1, 0.0))
            if (h > 0 and r.kind == "STANDARD" and nxt.kind == "STANDARD"
                    and sgn > 0 and r.tilt is None and nxt.tilt is None):
                z1 = _sag(vals[r.id]["radius"], vals[r.id]["conic"], h)
                z2 = _sag(vals[nxt.id]["radius"], vals[nxt.id]["conic"], h)
                if z1 is None or z2 is None:
                    out.append(Finding("Fehler", Msg(
                        "reports.check.sd_too_large", surface=lab,
                        h=float(h)), i))
                else:
                    e = t + z2 - z1
                    if e < min_edge:
                        out.append(Finding("Warnung", Msg(
                            "reports.check.edge_thin", surface=lab,
                            e=float(e), h=float(h), min=float(min_edge)),
                            i))
    if result.spot is not None:
        for fs in result.spot.fields:
            if fs.n_ok < fs.n_total:
                lost = fs.n_total - fs.n_ok
                out.append(Finding("Hinweis", Msg(
                    "reports.check.rays_lost", field=float(fs.field),
                    lost=int(lost), total=int(fs.n_total))))
    c = m.characteristics
    if c is not None and not c.afocal and c.f_number and c.f_number < 1.0:
        out.append(Finding("Hinweis", Msg("reports.check.fno_low",
                                          fno=float(c.f_number))))
    if not out:
        out.append(Finding("Hinweis", Msg("reports.check.none")))
    return out


__all__ = ["Finding", "build_length", "global_vertices", "prescription", "solve_text", "system_check"]
