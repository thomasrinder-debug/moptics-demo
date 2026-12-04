"""Strahloperanden, Parameterkurve (Universal Plot 1D) und Optimierung mit
Strahloperanden, geprüft am 60°-Prisma (examples/prisma_ablenkung.py)."""

import math
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(
        os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from moptics.design import universal as uv  # noqa: E402
from moptics.design.analyses import kern_k7  # noqa: E402
from moptics.design.build import build  # noqa: E402
from moptics.design.examples import achromat  # noqa: E402
from moptics.design.operands import RayOperand, RayTracer  # noqa: E402
from moptics.materials import GlassCatalog  # noqa: E402

from test_gui3d import _prisma  # noqa: E402

pytestmark = [
    pytest.mark.skipif(not kern_k7(), reason="braucht den Kern mit K7"),
    pytest.mark.filterwarnings("ignore:constrained_layout not applied"),
]

N = float(GlassCatalog("SCHOTT")["N-BK7"](0.6328))


def formel(eps1):
    e = np.radians(eps1)
    a = math.radians(60.0)
    s = N * np.sin(a - np.arcsin(np.sin(e) / N))
    with np.errstate(invalid="ignore"):
        return np.degrees(e + np.arcsin(s) - a)


def test_operanden_prisma():
    t = RayTracer(build(_prisma(49.25), engine="kern"))
    defl = t.evaluate(RayOperand("DEFL", -1)).value
    assert defl == pytest.approx(38.496, abs=1e-3)
    assert t.evaluate(RayOperand("RAID", 3)).value == pytest.approx(49.25)
    # Minimalablenkung: symmetrischer Durchgang, Brechungswinkel 30° innen
    assert t.evaluate(RayOperand("RAID", 5)).value == pytest.approx(
        30.0, abs=0.01)
    assert t.evaluate(RayOperand("RAGC", -1)).value == pytest.approx(
        math.cos(math.radians(defl)))
    assert t.evaluate(RayOperand("REAY", 3)).value == pytest.approx(
        0.0, abs=1e-9)


def test_operand_totalreflexion_mit_grund():
    t = RayTracer(build(_prisma(20.0), engine="kern"))
    v = t.evaluate(RayOperand("DEFL", -1))
    assert math.isnan(v.value) and "Totalreflexion" in v.reason
    # Einfallswinkel an der Fläche mit Totalreflexion gibt es noch
    raid = t.evaluate(RayOperand("RAID", 5)).value
    assert raid > math.degrees(math.asin(1 / N))


def test_parameterkurve_trifft_formel():
    s = uv.sweep(_prisma(49.25), uv.CellParameter("s2", "tilt_x"), 0.0,
                 90.0, 361, RayOperand("DEFL", -1))
    ok = ~np.isnan(s.y)
    assert np.nanmax(np.abs(s.y[ok] - formel(s.x[ok]))) < 1e-9
    k = int(np.nanargmin(s.y))
    assert s.x[k] == pytest.approx(49.25)
    assert s.y[k] == pytest.approx(38.496, abs=1e-3)
    first = s.x[ok][0]
    eps_gr = math.degrees(math.asin(N * math.sin(
        math.radians(60) - math.asin(1 / N))))
    assert eps_gr == pytest.approx(29.06, abs=0.01)
    assert first - 0.25 < eps_gr <= first
    assert all("Totalreflexion" in r for r in np.array(s.reasons)[~ok])
    text = s.csv()
    assert text.splitlines()[0].startswith("tilt_x")
    assert len(text.splitlines()) == 362


def test_parameterkurve_systemwert_und_effl():
    s = uv.sweep(_prisma(49.25), uv.SystemParameter("wavelength", 0),
                 0.45, 0.75, 7, RayOperand("DEFL", -1))
    assert np.all(np.diff(s.y) < 0)          # Dispersion: blau stärker
    s2 = uv.sweep(achromat(), uv.CellParameter("s2", "thickness"), 5.0,
                  40.0, 5, "EFFL")
    assert np.all(np.isfinite(s2.y)) and np.ptp(s2.y) > 0


def test_optimierung_minimalablenkung():
    from moptics.design import optimize as opt
    from moptics.design.document import Variable
    doc = _prisma(40.0)
    doc.set_solve("s2", "tilt_x", Variable())
    vars_ = opt.variables(doc)
    assert [v.kind for v in vars_] == ["value"]
    st = opt.OptSettings(operands=[opt.Operand("DEFL", 0.0, 1.0, -1)],
                         spot_weight=0.0, max_iter=50)
    res = opt.run(doc, st)
    assert res.x[0] == pytest.approx(49.25, abs=0.05)
    assert res.merit == pytest.approx(38.496, abs=1e-3)
    assert res.merit < res.merit_start
    opt.apply(doc, res)
    assert float(doc.row("s2").tilt_x.value) == pytest.approx(49.25,
                                                              abs=0.05)


@pytest.fixture
def win(qtbot):
    pytest.importorskip("pytestqt")
    from moptics.gui.app import wait_for_result
    from moptics.gui.main_window import MainWindow
    w = MainWindow(_prisma(49.25))
    w.ask = lambda: True
    qtbot.addWidget(w)
    w.show()
    assert wait_for_result(w)
    yield w
    w.calc.wait()


def test_fenster_parameterkurve(win, tmp_path):
    from moptics.gui.app import wait_for_result
    d = win.universal_dock
    assert d in win.docks
    d.show()
    d.raise_()
    d.set_parameter("cell", "tilt_x", "s2", 0.0, 90.0, 91)
    d.set_operand("DEFL", -1)
    d.redraw()
    s = d.sweep
    assert s is not None and len(s.x) == 91
    assert np.nanmin(s.y) == pytest.approx(38.5, abs=0.05)
    assert "ohne Wert" in d.info.text()
    d.as_list.setChecked(True)
    assert "Totalreflexion" in d.text.toPlainText()
    p = d.export_csv(str(tmp_path / "k.csv"))
    assert p and open(p, encoding="utf-8").read().count("\n") == 92
    # folgt Änderungen im Lens Data Editor (Glas)
    y0 = s.y.copy()
    win.doc.set_value("s3", "glass", "N-SF6")
    win.document_changed()
    assert wait_for_result(win)
    d.redraw()
    assert np.nanmin(d.sweep.y) > np.nanmin(y0) + 5
    # Systemwert: Wellenlänge
    d.set_parameter("system", ("wavelength", 0), None, 0.45, 0.7, 6)
    d.redraw()
    assert len(d.sweep.x) == 6
