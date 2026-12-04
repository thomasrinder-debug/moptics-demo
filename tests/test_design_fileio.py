"""Datei .mdesign: JSON hin und zurück, "inf" als Text, Formatversion."""

import json
import math

import pytest

from moptics.design import (
    FNumber, MarginalHeight, Pickup, Variable, load, save, templates,
)
from moptics.design import fileio


def full_doc():
    d = templates.lens_and_image()
    d.set_system(wavelengths=[(0.4861327, 1.0), (0.5875618, 2.0),
                              (0.6562725, 1.0)], primary=1,
                 fields=[(0.0, 1.0), (3.5, 1.0), (5.0, 0.5)])
    new = d.insert_row(3, radius="inf", thickness=2.0, comment="Filter")
    d.set_value(new, "glass", "N-BK7")
    d.set_solve(new, "radius", Pickup("s1", -1.0, 0.001))
    d.set_solve("s1", "radius", Variable())
    d.set_solve("s2", "thickness", MarginalHeight(0.25))
    d.set_solve("s2", "radius", FNumber(4.0))
    d.set_semi_diameter("s1", 6.5)
    d.set_value("s1", "conic", -0.5)
    d.notes = "Notiz mit Umlauten: ä ö ü ß, λ"
    return d


def test_rundreise_gleicher_zustand():
    d = full_doc()
    text = fileio.dumps(d)
    d2 = fileio.loads(text)
    assert fileio.to_dict(d2) == fileio.to_dict(d)
    assert d2.rows[0].thickness.value == math.inf
    assert isinstance(d2.row("s2").thickness.solve, MarginalHeight)
    assert d2.row("s4").radius.solve == Pickup("s1", -1.0, 0.001)
    assert d2.system.wavelengths[1] == (0.5875618, 2.0)
    # neue IDs nach dem Laden setzen die Zählung fort
    assert d2.insert_row(1) == "s5"


def test_unendlich_als_text_und_striktes_json():
    text = fileio.dumps(full_doc())
    assert "Infinity" not in text
    data = json.loads(text, parse_constant=lambda c: pytest.fail(c))
    assert data["rows"][0]["thickness"]["value"] == "inf"
    assert data["format"] == "moptics-design"
    assert data["schema_version"] == 1
    assert "revision" not in data


def test_speichern_und_laden(tmp_path):
    d = full_doc()
    p = tmp_path / "linse.mdesign"
    save(d, p)
    raw = p.read_bytes()
    assert "λ".encode("utf-8") in raw
    d2 = load(p)
    assert fileio.to_dict(d2) == fileio.to_dict(d)
    assert not d2.can_undo and d2.revision == 0


def test_neueres_format_wird_abgelehnt():
    data = fileio.to_dict(templates.lens_and_image())
    data["schema_version"] = 99
    with pytest.raises(ValueError, match="aktualisieren"):
        fileio.from_dict(data)
    with pytest.raises(ValueError):
        fileio.from_dict({"format": "etwas anderes"})


def test_unbekannte_systemangaben_werden_ignoriert():
    data = fileio.to_dict(templates.lens_and_image())
    data["system"]["kuenftige_angabe"] = 1
    d = fileio.from_dict(data)
    assert d.system.aperture_value == 10.0


def test_rechnung_nach_rundreise_gleich():
    from moptics.design import build
    d = full_doc()
    m1 = build(d)
    m2 = build(fileio.loads(fileio.dumps(d)))
    assert m1.resolved.values == m2.resolved.values
    assert m1.characteristics.efl == m2.characteristics.efl
