"""Führt alle Beispiele ohne Anzeige aus (Bilder nach examples/out)."""

import os
import runpy
import sys

import matplotlib
import pytest

matplotlib.use("Agg")

EX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                  "examples")
if EX not in sys.path:          # damit die Beispiele ``_common`` finden,
    sys.path.insert(0, EX)      # auch wenn nur diese Datei läuft
NAMES = ["lupe", "mikroskop", "blende", "duenne_linse", "achromat", "apochromat",
         "hubble", "weitwinkel", "optimierung", "fernrohr",
         "din_kollimator", "pupillen", "aberrationen", "spotdiagramm",
         "farbfehler", "gaussstrahl", "planplatte", "zweilinser",
         "kollimator_dick", "kollimator_real", "durchbiegung",
         "kollimator_oeffnung", "feldfehler", "laserdiode",
         "fernglas", "mikroskop160", "kamera"]


@pytest.mark.parametrize("name", NAMES)
def test_example_runs(name, monkeypatch):
    import matplotlib.pyplot as plt

    if not os.path.exists(os.path.join(EX, name + ".py")):
        # im Export (Repo moptics) fehlen bewusst ausgeschlossene Beispiele,
        # z. B. din_kollimator (Klausuraufgabe), siehe packaging/profile.toml
        pytest.skip(f"Beispiel {name}.py nicht in diesem Baum")
    monkeypatch.setattr(plt, "show", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", [name])
    runpy.run_path(os.path.join(EX, name + ".py"), run_name="__main__")
    plt.close("all")
    assert os.path.exists(os.path.join(EX, "out", name + ".png"))
