"""Halbdurchmesser wie Zemax: beschneidet nicht, nur die Flächenapertur;
Warnung bei Strahlen außerhalb; FLOAT nutzt den Halbdurchmesser der Blende
weiter als Bündelgröße."""

import numpy as np
import pytest

from moptics.design import sd_check
from moptics.design.analyses import Settings, _Launcher, compute
from moptics.design.aperture import circle
from moptics.design.build import build
from moptics.design.examples import achromat, bertele
from moptics.design.fileio import from_dict, to_dict


def _small_sd(doc, row="s3", sd=4.0):
    doc.row(row).semi_diameter = sd
    doc.revision += 1
    return doc


def _spot(doc):
    return compute(doc, Settings(extras=False)).spot.fields


def test_halbdurchmesser_beschneidet_nicht():
    ref = _spot(achromat())
    small = _spot(_small_sd(achromat()))
    assert [f.n_ok for f in small] == [f.n_ok for f in ref]
    assert [f.rms for f in small] == pytest.approx([f.rms for f in ref])
    assert not np.any(build(_small_sd(achromat())).compiled.ap_a[1:])


def test_flaechenapertur_beschneidet():
    doc = _small_sd(achromat())
    doc.set_aperture("s3", circle(4.0))
    ref = _spot(achromat())
    clip = _spot(doc)
    assert all(c.n_ok < r.n_ok for c, r in zip(clip, ref))


def test_warnung_ausserhalb():
    doc = _small_sd(achromat())
    r = compute(doc, Settings(extras=False))
    w = [i for i in r.issues if i.column == "semi_diameter"]
    assert len(w) == 1 and w[0].row_id == "s3" and w[0].level == "Warnung"
    assert "Halbdurchmesser" in str(w[0]) and "Flächenapertur" in str(w[0])
    out = sd_check.find(r.model, _Launcher(r.model, r.engine == "kern"))
    assert out[0].excess == pytest.approx(out[0].height - 4.0)
    assert out[0].height > 4.0
    # mit Flächenapertur: keine Warnung, dort wird ja abgeschnitten
    doc.set_aperture("s3", circle(4.0))
    r = compute(doc, Settings(extras=False))
    assert not [i for i in r.issues if i.column == "semi_diameter"]
    # passender Halbdurchmesser: keine Warnung
    r = compute(achromat(), Settings(extras=False))
    assert not [i for i in r.issues if i.column == "semi_diameter"]


def test_float_bleibt():
    """FLOAT: Halbdurchmesser der Blende legt das Bündel fest."""
    doc = bertele()
    stop = doc.stop_index
    m = build(doc)
    sd = doc.rows[stop].semi_diameter
    assert m.compiled.ap_a[stop] == pytest.approx(sd)
    c1 = m.characteristics
    doc.rows[stop].semi_diameter = 0.5 * sd
    doc.revision += 1
    c2 = build(doc).characteristics
    assert c2.d_ep == pytest.approx(0.5 * c1.d_ep, rel=1e-9)
    # und keine Warnung für die Blende selbst
    r = compute(bertele(), Settings(extras=False))
    assert not [i for i in r.issues if i.column == "semi_diameter"]


def test_alte_datei_ohne_apertur():
    """Alte .mdesign ohne „aperture“: keine automatische Apertur."""
    d = to_dict(_small_sd(achromat()))
    for row in d["rows"]:
        row.pop("aperture", None)
    doc = from_dict(d)
    assert all(r.aperture is None for r in doc.rows)
    assert doc.row("s3").semi_diameter == 4.0
