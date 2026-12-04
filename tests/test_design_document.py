"""Dokumentmodell: stabile IDs, Befehle, Rückgängig/Wiederholen."""

import math

import pytest

from moptics.design import (
    LensDocument, MarginalHeight, Pickup, Variable, templates,
)


def doc4():
    """OBJ, 1 (STO), 2, IMA."""
    d = templates.lens_and_image()
    d.clear_history()
    return d


def test_vorlage_aufbau():
    d = doc4()
    assert [r.id for r in d.rows] == ["s0", "s1", "s2", "s3"]
    assert [d.label(i) for i in range(4)] == ["OBJ", "STO", "2", "IMA"]
    assert d.object_infinite
    assert d.stop_index == 1


def test_leeres_system():
    d = templates.empty()
    assert [d.label(i) for i in range(3)] == ["OBJ", "STO", "IMA"]


def test_ids_stabil_beim_einfuegen_und_loeschen():
    d = doc4()
    d.set_solve("s2", "radius", Pickup("s1", -1.0))
    new = d.insert_row(1, radius=50, thickness=3, glass="N-SF5")
    assert new == "s4"
    assert d.index_of("s1") == 2 and d.index_of("s2") == 3
    # Pickup zeigt weiter auf dieselbe Fläche, nicht auf dieselbe Nummer
    assert d.row("s2").radius.solve.source == "s1"
    d.delete_row(new)
    # IDs werden nicht wiederverwendet
    assert d.insert_row(2) == "s5"


def test_loeschen_der_blende_verschiebt_sto():
    d = doc4()
    d.insert_row(2, radius=-80, thickness=2)
    d.delete_row("s1")
    assert d.label(1) == "STO"
    assert sum(r.is_stop for r in d.rows) == 1


def test_obj_und_ima_geschuetzt():
    d = doc4()
    with pytest.raises(ValueError):
        d.delete_row(0)
    with pytest.raises(ValueError):
        d.delete_row(3)
    with pytest.raises(ValueError):
        d.insert_row(0)
    with pytest.raises(ValueError):
        d.set_stop(3)


def test_eingabe_komma_und_unendlich():
    d = doc4()
    d.set_value(1, "radius", "87,5")
    assert d.row(1).radius.value == 87.5
    d.set_value(1, "radius", "∞")
    assert math.isinf(d.row(1).radius.value)
    d.set_value(1, "radius", "Infinity")
    assert math.isinf(d.row(1).radius.value)
    with pytest.raises(ValueError):
        d.set_value(1, "radius", "abc")
    with pytest.raises(ValueError):
        d.set_value(1, "thickness", "inf")    # nur beim Objekt


def test_wert_eintippen_hebt_loesung_auf_aber_nicht_variable():
    d = doc4()
    d.set_value("s2", "thickness", 90)
    assert d.row("s2").thickness.solve is None
    d.toggle_variable("s1", "radius")
    d.set_value("s1", "radius", 70)
    assert isinstance(d.row("s1").radius.solve, Variable)
    assert d.variables() == [("s1", "radius")]


def test_loesungen_nur_wo_erlaubt():
    d = doc4()
    with pytest.raises(ValueError):
        d.set_solve(1, "radius", MarginalHeight(0))
    with pytest.raises(ValueError):
        d.set_solve(1, "radius", Pickup("s2"))      # spätere Fläche
    with pytest.raises(ValueError):
        d.set_solve(0, "thickness", MarginalHeight(0))
    assert not d.can_undo                          # nichts abgelegt


def test_rueckgaengig_und_wiederholen():
    d = doc4()
    r0 = d.revision
    d.set_value(1, "radius", 80)
    new = d.insert_row(3, radius=40, thickness=2)
    d.set_system(aperture_value=20.0)
    assert d.revision == r0 + 3
    assert d.undo_label == "Systemdaten"
    d.undo()
    assert d.system.aperture_value == 10.0
    d.undo()
    with pytest.raises(KeyError):
        d.index_of(new)
    d.undo()
    assert d.row(1).radius.value == 100.0
    assert not d.can_undo
    d.redo()
    assert d.row(1).radius.value == 80.0
    d.redo()
    assert d.index_of(new) == 3
    # neue Änderung leert den Wiederholen-Stapel
    d.set_comment(1, "vorn")
    assert not d.can_redo


def test_gruppe_ist_ein_schritt():
    d = doc4()
    with d.group("Optimierung"):
        d.set_value(1, "radius", 90)
        d.set_value(2, "radius", -120)
        d.set_value(1, "thickness", 6)
    assert d.undo_label == "Optimierung"
    d.undo()
    assert d.row(1).radius.value == 100.0
    assert d.row(2).radius.value == -100.0
    assert d.row(1).thickness.value == 5.0
    assert not d.can_undo


def test_gruppe_mit_fehler_rollt_zurueck():
    d = doc4()
    with pytest.raises(ValueError):
        with d.group("kaputt"):
            d.set_value(1, "radius", 90)
            d.set_value(1, "radius", "xyz")
    assert d.row(1).radius.value == 100.0
    assert not d.can_undo


def test_ungueltige_systemdaten_werden_abgelehnt():
    d = doc4()
    with pytest.raises(ValueError):
        d.set_system(aperture_type="XYZ")
    assert d.system.aperture_type == "EPD"
    assert not d.can_undo


def test_references_to_und_paraxial_fokussieren():
    d = doc4()
    d.set_solve("s2", "glass", Pickup("s1"))
    assert d.references_to("s1") == [("s2", "glass")]
    d.set_value("s2", "thickness", 50)
    d.focus_paraxial()
    assert isinstance(d.row("s2").thickness.solve, MarginalHeight)


def test_doppelte_ids_und_fehlende_blende():
    with pytest.raises(ValueError):
        LensDocument(rows=templates.lens_and_image().rows[:1])
    rows = templates.lens_and_image().rows
    rows[1].is_stop = False
    with pytest.raises(ValueError):
        LensDocument(rows=rows)
