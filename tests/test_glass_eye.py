"""Katalog EYE: Augenmedien nach Atchison & Smith, JOSA A 22, 29 (2005).

Geprüft gegen die im Aufsatz gedruckten Werte: n(555 nm) aus Tabelle 5 und
die Abbezahlen V; die Umschreibung der Cauchy-Formel in die AGF-Formel 10
muss exakt sein. Zur Einordnung: Brechzahlen des Navarro-Auges (Tabelle 2,
F- und C-Linie) liegen bis auf 0,003 daneben, weil Tabelle 5 auf die
Le-Grand-Werte bei 555 nm skaliert ist.
"""

import numpy as np
import pytest

from moptics import GlassCatalog
from moptics.design import find_glass

CAUCHY = {  # A, B, C, D (λ in nm), n(555) gedruckt, V gedruckt
    "CORNEA": (1.361594, 6.009687e3, -6.760760e8, 5.908450e13, 1.376, 55.48),
    "AQUEOUS": (1.321631, 6.070796e3, -7.062305e8, 6.147861e13, 1.336, 50.37),
    "LENS-HIGH": (1.389248, 6.521218e3, -6.110661e8, 5.908191e13, 1.406,
                  47.32),
    "LENS-LOW": (1.369486, 6.428455e3, -6.023738e8, 5.824149e13, 1.386,
                 45.64),
    "VITREOUS": (1.322357, 5.560240e3, -5.817391e8, 5.036810e13, 1.336,
                 51.30),
    "LENS": (1.404729, 6.593888e3, -6.178756e8, 5.974030e13, None, None),
}
NAVARRO = {  # Tabelle 2: n bei 486,1 und 656,3 nm
    "CORNEA": (1.3807, 1.37405), "AQUEOUS": (1.3422, 1.3354),
    "LENS": (1.42625, 1.4175), "VITREOUS": (1.3407, 1.3341),
}


@pytest.fixture(scope="module")
def eye():
    return GlassCatalog("EYE")


def cauchy(c, wl_um):
    lam = np.asarray(wl_um) * 1000.0
    A, B, C, D = c[:4]
    return A + B / lam**2 + C / lam**4 + D / lam**6


@pytest.mark.parametrize("name", sorted(CAUCHY))
def test_cauchy_exakt(eye, name):
    wl = np.linspace(0.38, 0.9, 53)
    np.testing.assert_allclose(eye[name](wl), cauchy(CAUCHY[name], wl),
                               rtol=1e-13)


@pytest.mark.parametrize("name", [k for k in CAUCHY if CAUCHY[k][4]])
def test_gedruckte_werte(eye, name):
    c = CAUCHY[name]
    assert abs(float(eye[name](0.555)) - c[4]) < 1e-6
    # V im Aufsatz vermutlich mit leicht anderen Linien; auf 0,1 genau
    assert abs(eye[name].vd - c[5]) < 0.1


@pytest.mark.parametrize("name", sorted(NAVARRO))
def test_navarro_auge_nahe(eye, name):
    nF, nC = NAVARRO[name]
    assert abs(float(eye[name](0.4861)) - nF) < 3e-3
    assert abs(float(eye[name](0.6563)) - nC) < 3e-3


def test_im_designer_waehlbar():
    assert find_glass("CORNEA", ["SCHOTT", "EYE"]).catalog == "EYE"
