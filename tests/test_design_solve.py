"""Lösungen M und P, ein Durchlauf von vorn nach hinten."""

import math

import numpy as np
import pytest

from moptics.design import (
    EdgeThickness, FNumber, MarginalHeight, Pickup, build, resolve,
    templates,
)
from moptics.paraxial import cardinal_points, system_matrix


def test_m_loesung_trifft_den_paraxialen_fokus():
    d = templates.lens_and_image()
    res = resolve(d)
    assert res.ok
    m = build(d, engine="numpy")
    cp = cardinal_points(m.system, d.system.primary_wavelength)
    assert math.isclose(res.values["s2"]["thickness"], cp.bfl, rel_tol=1e-12)
    # Randstrahlhöhe auf IMA ist null
    assert abs(res.marginal[-2][0]) < 1e-12


def test_m_loesung_haengt_nicht_von_der_apertur_ab():
    d = templates.lens_and_image()
    t1 = resolve(d).values["s2"]["thickness"]
    d.set_system(aperture_value=40.0)
    assert resolve(d).values["s2"]["thickness"] == t1
    d.set_system(aperture_type="FNUM", aperture_value=4.0)
    assert resolve(d).values["s2"]["thickness"] == t1


def test_m_loesung_endliches_objekt_gibt_abbildung():
    d = templates.lens_and_image()
    d.set_value(0, "thickness", 300.0)
    d.set_system(field_type="HEIGHT", fields=[(0.0, 1.0), (5.0, 1.0)])
    m = build(d, engine="numpy")
    assert m.ok, m.issues
    M = system_matrix(m.system, d.system.primary_wavelength, 0,
                      len(d.rows) - 1)
    assert abs(M[0, 1]) < 1e-9          # B = 0: Objekt wird scharf abgebildet
    assert not m.warnings


def test_m_loesung_mit_hoehe_bei_epd():
    d = templates.lens_and_image()
    d.set_solve("s2", "thickness", MarginalHeight(1.25))
    res = resolve(d)
    assert res.scale == 5.0             # EPD/2 bei unendlichem Objekt
    assert math.isclose(res.marginal[-2][0], 1.25, rel_tol=1e-12)
    assert res.values["s2"]["thickness"] < resolve(
        templates.lens_and_image()).values["s2"]["thickness"]


def test_m_loesung_mit_hoehe_bei_endlichem_objekt_und_epd():
    d = templates.lens_and_image()
    d.set_value(0, "thickness", 200.0)
    d.set_system(field_type="HEIGHT")
    d.set_solve("s2", "thickness", MarginalHeight(-0.5))
    res = resolve(d)
    # Blende auf Fläche 1: Eintrittspupille = Fläche 1, Randstrahl dort 5 mm
    assert math.isclose(res.marginal[0][0], 5.0, rel_tol=1e-12)
    assert math.isclose(res.marginal[-2][0], -0.5, rel_tol=1e-12)


def test_m_loesung_mit_hoehe_bei_float():
    d = templates.lens_and_image()
    d.set_system(aperture_type="FLOAT")
    d.set_semi_diameter("s1", 4.0)
    d.set_solve("s2", "thickness", MarginalHeight(0.4))
    res = resolve(d)
    assert res.ok
    assert math.isclose(res.marginal[-2][0], 0.4, rel_tol=1e-12)


def test_float_ohne_halbdurchmesser_ist_fehler():
    d = templates.lens_and_image()
    d.set_system(aperture_type="FLOAT")
    m = build(d)
    assert not m.ok
    assert m.errors[0].column == "semi_diameter"


def test_m_mit_hoehe_ohne_bekannte_oeffnung_warnt():
    d = templates.lens_and_image()
    d.set_system(aperture_type="FNUM", aperture_value=4.0)
    d.set_value("s2", "thickness", 80.0)
    d.set_solve("s2", "thickness", MarginalHeight(1.0))
    res = resolve(d)
    assert res.values["s2"]["thickness"] == 80.0
    assert res.warnings[0].column == "thickness"


def test_radius_pickup_skaliert_die_kruemmung():
    d = templates.lens_and_image()
    d.set_value("s1", "radius", 80.0)
    d.set_solve("s2", "radius", Pickup("s1", scale=-1.0))
    res = resolve(d)
    assert res.values["s2"]["radius"] == -80.0
    # Krümmung: c = 0.5 · (1/80) + 0.0025 → r = 1/(0.00625 + 0.0025)
    d.set_solve("s2", "radius", Pickup("s1", scale=0.5, offset=0.0025))
    r = resolve(d).values["s2"]["radius"]
    assert math.isclose(r, 1.0 / (0.5 / 80.0 + 0.0025), rel_tol=1e-14)
    # eben bleibt eben, auch mit Faktor
    d.set_value("s1", "radius", "inf")
    d.set_solve("s2", "radius", Pickup("s1", scale=-3.0))
    assert math.isinf(resolve(d).values["s2"]["radius"])


def test_dicken_und_glas_pickup():
    d = templates.lens_and_image()
    new = d.insert_row(3, radius=60.0, thickness=4.0)
    d.set_solve(new, "glass", Pickup("s1"))
    d.set_solve(new, "thickness", Pickup("s1", scale=2.0, offset=1.0))
    res = resolve(d)
    assert res.values[new]["glass"] == "N-BK7"
    assert res.values[new]["thickness"] == 11.0
    assert res.materials[new] is res.materials["s1"]


def test_pickup_auf_geloeschte_flaeche_ist_fehler():
    d = templates.lens_and_image()
    new = d.insert_row(1, radius=200.0, thickness=3.0)
    d.set_solve("s2", "radius", Pickup(new, -1.0))
    d.delete_row(new)
    res = resolve(d)
    assert not res.ok
    assert res.errors[0].row_id == "s2"
    assert res.values["s2"]["radius"] == -100.0   # letzter Wert bleibt


def test_lösung_wirkt_in_reihenfolge():
    """Ein Pickup auf eine M-gelöste Dicke sieht den gelösten Wert."""
    d = templates.lens_and_image()
    d.insert_row(3, thickness=1.0)
    s4 = d.rows[3].id
    d.set_solve(s4, "thickness", Pickup("s2", scale=0.0, offset=7.0))
    res = resolve(d)
    assert res.values[s4]["thickness"] == 7.0
    d.set_solve(s4, "thickness", Pickup("s2"))
    res = resolve(d)
    assert res.values[s4]["thickness"] == res.values["s2"]["thickness"]


def test_unbekanntes_glas_ist_fehler():
    d = templates.lens_and_image()
    d.set_value("s1", "glass", "GIBTSNICHT")
    m = build(d)
    assert not m.ok
    assert m.errors[0].column == "glass"


def test_f_loesung_ergibt_blendenzahl():
    d = templates.lens_and_image()          # EPD 10, Objekt im Unendlichen
    d.set_solve("s2", "radius", FNumber(5.0))
    res = resolve(d)
    assert res.ok and not res.warnings
    assert res.values["s2"]["radius"] != -100.0
    c = build(d, engine="numpy").characteristics
    assert c.f_prime == pytest.approx(50.0, rel=1e-9)
    assert c.f_number == pytest.approx(5.0, rel=1e-9)


def test_f_loesung_vor_der_blende_warnt():
    d = templates.lens_and_image()
    d.set_system(aperture_type="FLOAT")
    d.set_semi_diameter("s1", 5.0)
    d.set_stop("s2")
    d.set_solve("s1", "radius", FNumber(5.0))
    res = resolve(d)
    assert res.values["s1"]["radius"] == 100.0
    assert any(w.column == "radius" for w in res.warnings)


def test_randdicke_loesung():
    d = templates.lens_and_image()          # R = ±100, bikonvex
    d.set_solve("s1", "thickness", EdgeThickness(2.0, 10.0))
    res = resolve(d)
    sag = 100.0 - math.sqrt(100.0**2 - 10.0**2)
    assert res.values["s1"]["thickness"] == pytest.approx(2.0 + 2 * sag)
    d.set_solve("s1", "thickness", EdgeThickness(2.0))   # ohne Höhe, ohne U
    assert any(w.column == "thickness" for w in resolve(d).warnings)


def test_write_resolved_schreibt_werte_ohne_rueckgaengig():
    d = templates.lens_and_image()
    d.clear_history()
    res = resolve(d)
    assert d.write_resolved(res)
    assert d.row("s2").thickness.value == res.values["s2"]["thickness"]
    assert not d.can_undo
    assert not d.write_resolved(resolve(d))


def test_paraxiale_linse():
    d = templates.lens_and_image()
    d.set_kind("s1", "PARAXIAL")
    d.set_value("s1", "focal_length", 50.0)
    d.set_value("s1", "glass", "")
    d.set_value("s2", "radius", "inf")
    res = resolve(d)
    # dünne Linse f = 50, danach 5 mm Luft: Fokus 45 mm hinter Fläche 2
    assert math.isclose(res.values["s2"]["thickness"], 45.0, rel_tol=1e-12)
    np.testing.assert_allclose(res.marginal[-2][0], 0.0, atol=1e-12)


def test_warnung_bei_feldtyp_und_strahlzielung():
    d = templates.lens_and_image()
    d.set_system(field_type="HEIGHT", ray_aiming="CHIEF")
    res = resolve(d)
    assert len(res.warnings) == 1     # Strahlzielung prüft analyses.py
    d.set_system(aperture_type="NA", aperture_value=0.1)
    assert not resolve(d).ok
