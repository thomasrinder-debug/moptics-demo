"""Spiegel, Coordinate Breaks und Tilt/Decenter im Dokumentmodell.

Gerechnet wird mit numpy (die Kern-Anbindung folgt mit K7); die Tests
prüfen Modell, Geometrie (Global Vertex), Werkzeuge und Beispiele.
"""

import math

import numpy as np
import pytest

from moptics.design import examples, fileio, geometry, lens_tools, reports
from moptics.design.analyses import Settings, compute
from moptics.design.build import build_system
from moptics.design.document import (
    Cell, LensDocument, Pickup, SurfaceRow, SurfaceTilt,
    SystemData, TiltDecenter,
)
from moptics.design.solve import resolve
from moptics.design.templates import lens_and_image

NUMPY = Settings(engine="numpy")


def _frames(doc, reference=1):
    return geometry.frames(doc.rows, resolve(doc), reference=reference)


# --- Modell ---------------------------------------------------------------
def test_tiltdecenter_umkehrung():
    td = TiltDecenter(1.0, -2.0, 3.0, 4.0, 5.0, 0)
    rv = td.reversed()
    assert rv == TiltDecenter(-1.0, 2.0, -3.0, -4.0, -5.0, 1)
    R, o = geometry.apply(np.eye(3), np.zeros(3), td)
    R, o = geometry.apply(R, o, rv)
    assert np.allclose(R, np.eye(3)) and np.allclose(o, 0.0, atol=1e-12)


def test_cb_regeln():
    doc = lens_and_image()
    cb = doc.insert_row(2, kind="COORDBRK", tilt_x=10.0)
    doc.check()
    with pytest.raises(ValueError):
        doc.set_value(cb, "glass", "N-BK7")
    with pytest.raises(ValueError):
        doc.set_stop(cb)
    with pytest.raises(ValueError):
        doc.set_order(cb, 2)
    doc.set_order(cb, 1)
    assert doc.row(cb).order == 1
    doc.undo()
    assert doc.row(cb).order == 0


def test_spiegel_text_und_regeln():
    doc = lens_and_image()
    doc.set_value(2, "glass", "mirror")
    assert doc.row(2).glass.value == "MIRROR" and doc.row(2).is_mirror
    with pytest.raises(ValueError):
        doc.set_value(0, "glass", "MIRROR")


def test_tilt_setzen_und_rueckgaengig():
    doc = lens_and_image()
    t = SurfaceTilt(TiltDecenter(decenter_y=1.0))
    doc.set_tilt(1, t)
    assert doc.row(1).tilt == t
    doc.set_tilt(1, SurfaceTilt())          # alles 0 → None
    assert doc.row(1).tilt is None
    doc.undo()
    assert doc.row(1).tilt == t
    # Quelle hinter der Fläche ist verboten
    with pytest.raises(ValueError):
        doc.set_tilt(1, SurfaceTilt(TiltDecenter(), TiltDecenter(),
                                    "PICKUP", doc.rows[2].id))


def test_pickup_minus_eins_fuer_cb():
    doc = lens_and_image()
    a = doc.insert_row(2, kind="COORDBRK", tilt_y=7.0)
    b = doc.insert_row(3, kind="COORDBRK")
    doc.set_solve(b, "tilt_y", Pickup(a, -1.0))
    res = resolve(doc)
    assert res.ok
    assert res.values[b]["tilt_y"] == pytest.approx(-7.0)
    before, _ = res.tilts[b]
    assert before.tilt_y == pytest.approx(-7.0)


def test_dateiformat_rundreise():
    for make in (examples.newton, examples.fold_mirror,
                 examples.off_axis_parabola):
        doc = make()
        back = fileio.loads(fileio.dumps(doc))
        assert fileio.to_dict(back) == fileio.to_dict(doc)
    # alte Dateien ohne die neuen Schlüssel laden weiter
    d = fileio.to_dict(examples.achromat())
    assert all("tilt" not in r and "order" not in r for r in d["rows"])


# --- Geometrie ------------------------------------------------------------
def test_frames_gleich_numpy_global_transforms():
    """Scheitel und Achsen aus geometry.frames stimmen mit den globalen
    Transformationen des numpy-Systems überein (ohne CB-Hilfsebenen, die
    die numpy-Brücke verschiebt)."""
    for make in (examples.newton, examples.fold_mirror,
                 examples.off_axis_parabola):
        doc = make()
        res = resolve(doc)
        fr = geometry.frames(doc.rows, res, doc.system.object_reference,
                             reference=0)
        gt = build_system(doc, res).global_transforms()
        for i, r in enumerate(doc.rows):
            if r.kind == "COORDBRK":
                continue
            R, t = gt[i]
            assert np.allclose(t, fr[i].o, atol=1e-9), (make.__name__, i)
            assert np.allclose(R.T, fr[i].R, atol=1e-12), (make.__name__, i)


def test_global_vertex_newton():
    doc = examples.newton()
    fr = _frames(doc)
    ima = fr[-1]
    assert np.allclose(fr[1].o, 0.0)
    # Fangspiegel 600 mm vor dem Hauptspiegel, Bild 150 mm seitlich
    assert np.allclose(fr[3].o, [0.0, 0.0, -600.0])
    assert np.allclose(ima.o, [0.0, -150.0, -600.0])
    # Bildnormale (lokales z) zeigt nach −y
    assert np.allclose(ima.R[:, 2], [0.0, -1.0, 0.0], atol=1e-12)
    assert [f.direction for f in fr] == [1, -1, -1, 1, 1, 1]


# --- Werkzeuge ------------------------------------------------------------
def test_faltspiegel_einfuegen():
    doc = lens_and_image()
    doc.set_solve("s2", "thickness", None)
    doc.set_value("s2", "thickness", 50.0)
    d = doc.insert_row(3, comment="Falte", thickness=40.0)
    r_ima = len(doc.rows) - 1
    n = len(doc.rows)
    cb1, cb2 = lens_tools.add_fold_mirror(doc, d, 90.0, "X")
    assert len(doc.rows) == n + 2
    assert doc.row(d).is_mirror
    assert doc.row(cb1).tilt_x.value == pytest.approx(45.0)
    assert isinstance(doc.row(cb2).tilt_x.solve, Pickup)
    assert float(doc.row(cb2).thickness.value) == pytest.approx(-40.0)
    doc.check()
    fr = _frames(doc)
    # Bild 40 mm über der Faltstelle, Achse nach +y gedreht
    i_m = doc.index_of(d)
    assert np.allclose(fr[-1].o - fr[i_m].o, [0.0, 40.0, 0.0], atol=1e-9)
    # ein Schritt rückgängig stellt alles her
    doc.undo()
    assert len(doc.rows) == n and not doc.row(d).is_mirror
    assert r_ima == len(doc.rows) - 1


def test_faltspiegel_braucht_hilfsflaeche():
    doc = lens_and_image()
    with pytest.raises(ValueError):
        lens_tools.add_fold_mirror(doc, 1, 90.0)     # gekrümmte Glasfläche


def test_verkippen_kehrt_ins_alte_system_zurueck():
    """Gruppe bis zur letzten Linsenfläche (deren Dicke eine Lösung M
    trägt): dahinter liegt alles wie vorher."""
    doc = examples.achromat()
    before = _frames(doc, reference=0)
    ids = [r.id for r in doc.rows]
    lens_tools.tilt_decenter_elements(doc, 2, 4, decenter_y=0.5,
                                      tilt_x=2.0, tilt_z=30.0)
    doc.check()
    after = _frames(doc, reference=0)
    assert doc.row(ids[4]).thickness.solve is None      # festgeschrieben
    for k in (0, 1, 5):
        i = doc.index_of(ids[k])
        assert np.allclose(after[i].o, before[k].o, atol=1e-9), k
        assert np.allclose(after[i].R, before[k].R, atol=1e-12), k
    # die Gruppe selbst ist verschoben und verkippt
    j = doc.index_of(ids[3])
    assert not np.allclose(after[j].o, before[3].o)
    doc.undo()
    assert [r.id for r in doc.rows] == ids


def test_umkehren():
    doc = examples.achromat()
    r1 = [float(doc.rows[i].radius.value) for i in (1, 2, 3)]
    t1 = float(doc.rows[1].thickness.value)
    g1 = doc.rows[1].glass.value
    g2 = doc.rows[2].glass.value
    lens_tools.reverse_elements(doc, 1, 3)
    assert [float(doc.rows[i].radius.value) for i in (1, 2, 3)] == \
        pytest.approx([-r1[2], -r1[1], -r1[0]])
    assert doc.rows[1].glass.value == g2 and doc.rows[2].glass.value == g1
    assert float(doc.rows[2].thickness.value) == pytest.approx(t1)


# --- Beispiele ------------------------------------------------------------
def test_newton_scharf_und_vollstaendig():
    r = compute(examples.newton(), NUMPY)
    assert r.model.ok
    c = r.model.characteristics
    assert c.f_prime == pytest.approx(750.0)
    assert c.s_AF == pytest.approx(150.0)
    f0 = r.spot.fields[0]
    assert f0.n_ok == f0.n_total and f0.rms < 1e-9
    assert all(f.n_ok == f.n_total for f in r.spot.fields)
    # Koma wächst linear mit dem Feld
    assert r.spot.fields[2].rms == pytest.approx(2 * r.spot.fields[1].rms,
                                                 rel=0.05)


def test_m_loesung_hinter_spiegeln():
    doc = examples.newton()
    res = resolve(doc)
    assert res.values["s4"]["thickness"] == pytest.approx(150.0)
    assert res.indices[2] < 0 < res.indices[-1]


def test_faltspiegel_beispiel():
    r = compute(examples.fold_mirror(), NUMPY)
    assert r.model.ok
    assert all(f.n_ok == f.n_total for f in r.spot.fields)
    assert r.spot.fields[0].rms < 0.02


def test_oap_auf_der_achse_stigmatisch():
    r = compute(examples.off_axis_parabola(), NUMPY)
    assert r.model.characteristics.f_prime == pytest.approx(500.0)
    f0 = r.spot.fields[0]
    assert f0.n_ok == f0.n_total and f0.rms < 1e-9


def test_bericht_mit_global_vertex_und_ohne_falsche_warnung():
    for make in (examples.newton, examples.fold_mirror,
                 examples.off_axis_parabola):
        r = compute(make(), NUMPY)
        p = reports.prescription(r)
        assert p["vertices"] and len(p["vertices"]) == len(r.model.doc_rows)
        assert any(s["tilt"] for s in p["surfaces"])
        for f in reports.system_check(r):
            assert "negativ" not in f.text, (make.__name__, f.text)
            assert f.level != "Fehler"
        assert reports.build_length(r.model) is None
    r = compute(examples.achromat(), NUMPY)
    assert reports.prescription(r)["vertices"] is None
    assert reports.build_length(r.model) is not None


def test_kippungen_paraxial_ignoriert():
    """Paraxial wie Zemax: Kenngrößen des verkippten Systems = die des
    Systems ohne Kippungen."""
    doc = examples.fold_mirror()
    r = compute(doc, NUMPY)
    assert any(i.level == "Hinweis" and "Kippungen" in i.text
               for i in r.issues)
    # Brennweite der Linse allein
    plain = lens_and_image()
    plain.set_solve("s2", "thickness", None)
    rp = compute(plain, NUMPY)
    assert r.model.characteristics.f_prime == pytest.approx(
        rp.model.characteristics.f_prime)


def test_ohne_kippung_unveraendert():
    """Ein Dokument ohne CB/Tilt baut wie bisher (kein verkippter Pfad)."""
    doc = examples.achromat()
    assert not resolve(doc).tilted
    s = build_system(doc, resolve(doc))
    assert all(e.tilt == (0.0, 0.0, 0.0) for e in s.entries)


def test_coaxialer_cassegrain_ohne_cb():
    """Zwei Spiegel ohne Kippung: Schnittweite über die gefaltete
    Paraxialrechnung richtig (numpy zählte sie hinter dem zweiten Spiegel
    falsch)."""
    rows = [
        SurfaceRow("o", thickness=Cell(math.inf)),
        SurfaceRow("p", radius=Cell(-800.0), thickness=Cell(-300.0),
                   glass=Cell("MIRROR"), is_stop=True, semi_diameter=50.0),
        SurfaceRow("s", radius=Cell(-300.0), thickness=Cell(400.0),
                   glass=Cell("MIRROR"), semi_diameter=20.0),
        SurfaceRow("i"),
    ]
    doc = LensDocument("Cassegrain", SystemData(aperture_value=100.0),
                       rows)
    r = compute(doc, NUMPY)
    c = r.model.characteristics
    # Matrizen von Hand: f1 = 400, Abstand 300, f2 = +150 (konvex, n′ = +1)
    f1, d, f2 = 400.0, 300.0, -150.0
    efl = 1.0 / (1 / f1 + 1 / f2 - d / (f1 * f2))
    bfl = efl * (1 - d / f1)
    assert abs(c.f_prime) == pytest.approx(abs(efl), rel=1e-9)
    assert c.s_AF == pytest.approx(bfl, rel=1e-9)
