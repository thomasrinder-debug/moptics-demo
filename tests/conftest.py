"""Gemeinsame Hilfen für die Tests."""

import os
import sys

import matplotlib

matplotlib.use("Agg")

# Oberfläche in den Tests deutsch, unabhängig von Systemsprache und
# gespeicherter Wahl (GUI_KONZEPT B.15.6)
os.environ.setdefault("MOPTICS_LANG", "de")
# Einstellungen (Sprache, Modus, Fensteranordnung) in eine Wegwerf-INI statt
# in die Registry des Benutzers; je Test frisch (Fixture unten)
import tempfile  # noqa: E402

_SETTINGS_DIR = tempfile.mkdtemp(prefix="moptics_test_")
os.environ["MOPTICS_SETTINGS"] = os.path.join(_SETTINGS_DIR, "global.ini")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

from moptics import (  # noqa: E402
    AIR, CircularAperture, GlassCatalog, OpticalSystem, Plane, Spherical,
)


def _kern_demo() -> bool:
    from moptics import kern
    return bool(getattr(kern._kern, "DEMO", False)) if kern._kern else False


# Demo-Kern (Cargo-Feature demo): 6 Flächen, 99 Strahlen, keine Optimierung.
# Dann läuft die Python-Seite als Demo, und Tests, die mehr brauchen, tragen
# die Markierung ``nur_alpha`` und werden übersprungen.
KERN_DEMO = _kern_demo()
nur_alpha = pytest.mark.skipif(
    KERN_DEMO, reason="braucht den vollen Kern (Demo: 6 Flächen, 99 Strahlen, "
                      "keine Optimierung)")


# Tests, die mit dem Demo-Kern nicht laufen können (Datei oder Datei::Test)
NUR_ALPHA = {
    "test_performance.py": "Zehntausende Strahlen",
    "test_demo.py::test_alpha_ohne_grenze": "Profil alpha",
    "test_demo.py::test_gui_alpha_ohne_hinweis": "Profil alpha",
    "test_design_analyses.py::test_achromat_vollstaendig[numpy]": "numpy",
    "test_design_analyses.py::test_bertele_rechnet": "14 Flächen",
    "test_design_analyses.py::test_beispiele_vollstaendig": "alle Beispiele",
    "test_design_extras.py::test_bertele_verzeichnung_positiv": "14 Flächen",
    "test_design_extras.py::test_optimieren_auf_brennweite": "Optimierung",
    "test_design_extras.py::test_hammer_mit_grenzen": "Optimierung",
    "test_design_geometry.py::test_verkippen_kehrt_ins_alte_system_zurueck":
        "mehr als 6 Flächen",
    "test_gui.py::test_beispiele_achromat_und_bertele": "14 Flächen",
    "test_gui.py::test_optimieren_dialog": "Optimierung",
    "test_gui3d.py::test_auswahl_feld_wellenlaenge_flaechen": "14 Flächen",
    "test_gui3d.py::test_vignettierte_ausblenden": "14 Flächen",
    "test_k9a_designer.py::test_ohne_kern_klarer_hinweis": "numpy",
    "test_k9a_designer.py::test_optimierung_gitter_variable": "Optimierung",
    "test_sd_check.py::test_float_bleibt": "14 Flächen",
    "test_universal.py::test_optimierung_minimalablenkung": "Optimierung",
    "test_trace.py::test_reference_matches_compiled": "numpy",
    "test_trace.py::test_conic_mirror_system_focus": "mehr als 99 Strahlen",
}


def pytest_collection_modifyitems(config, items):
    if not KERN_DEMO:
        return
    for item in items:
        name = item.nodeid.split("tests/", 1)[-1]
        why = NUR_ALPHA.get(name) or NUR_ALPHA.get(name.split("::", 1)[0])
        if why or item.get_closest_marker("nur_alpha") is not None:
            item.add_marker(pytest.mark.skipif(
                True, reason=f"Demo-Kern: {why or 'voller Kern nötig'}"))


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "nur_alpha: braucht den vollen Kern, nicht in der Demo")


@pytest.fixture(autouse=True)
def _profil_voll(monkeypatch):
    """Mit vollem Kern rechnen die Tests mit vollem Umfang, auch im Export
    der Demo (``moptics/_profil.py`` mit ``PROFIL = "demo"``); die Grenze
    der Demo prüft ``tests/test_demo.py`` mit dem Fixture ``demo``. Mit dem
    Demo-Kern bleibt das Profil ``demo``."""
    from moptics import _profil
    monkeypatch.setattr(_profil, "PROFIL", "demo" if KERN_DEMO else "alpha")


@pytest.fixture(autouse=True)
def _settings_tmp(tmp_path, monkeypatch):
    """Jeder Test liest und schreibt Einstellungen nur in tmp_path."""
    monkeypatch.setenv("MOPTICS_SETTINGS", str(tmp_path / "settings.ini"))


@pytest.fixture(scope="session")
def schott():
    return GlassCatalog("SCHOTT")


def build_achromat(schott, image_distance=227.5897, ap=20.0):
    """Achromat aus dev/testAchromatOB.m (N-SK4 / LF5)."""
    s = OpticalSystem("Achromat")
    s.add(Plane(name="Objekt"), 30.0, AIR)
    s.add(Spherical(237.9819, CircularAperture(ap), "S1"), 25.0, schott["N-SK4"])
    s.add(Spherical(-52.9381, CircularAperture(ap), "S2"), 1.82, AIR)
    s.add(Spherical(-50.3221, CircularAperture(ap), "S3"), 2.5, schott["LF5"])
    s.add(Spherical(-448.8330, CircularAperture(ap), "S4"), image_distance, AIR)
    s.add(Plane(name="Bild"))
    return s


@pytest.fixture
def achromat(schott):
    return build_achromat(schott)


try:  # Rechner ohne pytest-qt (z. B. nur Kern): Fenstertests überspringen
    import pytestqt  # noqa: F401
except ImportError:
    @pytest.fixture
    def qtbot():
        pytest.skip("pytest-qt nicht installiert")
