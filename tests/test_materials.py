"""Tests der Materialien und des AGF-Lesers."""

import math

import numpy as np
import pytest

from moptics import AIR, VACUUM, ConstantIndex, GlassCatalog, available_catalogs
from moptics.materials import FORMULAS, FORMULA_NAMES


def test_nbk7(schott):
    g = schott["N-BK7"]
    assert abs(g.nd - 1.5168) < 2e-4
    assert abs(g.vd - 64.17) < 0.1
    assert g.formula == 2


def test_all_schott_nd_vs_catalog(schott):
    """Berechnetes nd gegen Katalogwert für alle Gläser (Toleranz 1e-3)."""
    bad = []
    formulas = set()
    for g in schott:
        formulas.add(g.formula)
        if math.isnan(g.nd_catalog) or g.nd_catalog == 0.0:
            continue
        if abs(g.nd - g.nd_catalog) > 1e-3:
            bad.append((g.name, g.nd, g.nd_catalog))
    print(f"SCHOTT: {len(schott)} Gläser, Formeln {sorted(formulas)}")
    assert not bad, bad


@pytest.mark.parametrize("name", available_catalogs())
def test_formula_coverage_all_catalogs(name):
    """Alle mitgelieferten Kataloge: Formeln bekannt, nd stimmt mit Katalogwert."""
    cat = GlassCatalog(name)
    counts = {}
    bad = []
    for g in cat:
        counts[g.formula] = counts.get(g.formula, 0) + 1
        if g.formula not in FORMULAS:
            continue
        if math.isnan(g.nd_catalog) or g.nd_catalog <= 1.0:
            continue
        try:
            nd = g.nd
        except (ValueError, FloatingPointError):
            bad.append((g.name, g.formula, "Fehler"))
            continue
        if not (abs(nd - g.nd_catalog) < 2e-3):
            bad.append((g.name, g.formula, nd, g.nd_catalog))
    print(name, {FORMULA_NAMES.get(k, k): v for k, v in sorted(counts.items())})
    unknown = [k for k in counts if k not in FORMULAS]
    assert not unknown, f"unbekannte Formeln {unknown}"
    # Einzelne Katalogeinträge sind in den Quelldateien inkonsistent (nd in der
    # NM-Zeile passt nicht zu den Koeffizienten, z. B. 4 von 120 in NHG);
    # mehr als 5 % wäre ein Fehler der Formel.
    if bad:
        print(f"  {name}: {len(bad)} inkonsistente Einträge: {[b[0] for b in bad]}")
    assert len(bad) <= max(4, 0.05 * len(cat)), bad[:10]


def test_vectorized_and_vd(schott):
    g = schott["F2"]
    wl = np.linspace(0.4, 0.7, 7)
    n = g(wl)
    assert n.shape == wl.shape
    assert np.all(np.diff(n) < 0)  # normale Dispersion
    assert abs(g.vd - g.vd_catalog) < 0.2


def test_air_vacuum_constant():
    assert VACUUM(0.55) == 1.0
    assert abs(AIR(0.55) - 1.000278) < 2e-6
    assert AIR(np.array([0.4, 0.7])).shape == (2,)
    m = ConstantIndex(1.5, "Glas")
    assert m(0.4) == 1.5 and m.vd == math.inf


def test_catalog_access(schott):
    assert "N-BK7" in schott
    assert schott["n-bk7"].name == "N-BK7"
    with pytest.raises(KeyError):
        schott["GIBTESNICHT"]
    with pytest.raises(FileNotFoundError):
        GlassCatalog("KEINKATALOG")
    hits = schott.find(nd=1.5168, vd=64.17, tol=1e-3, tol_vd=0.5)
    assert any(g.name == "N-BK7" for g in hits)
    assert len(schott.names()) == len(schott)
