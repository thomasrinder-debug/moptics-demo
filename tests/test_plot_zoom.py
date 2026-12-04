"""Zoom und Verschieben in den 2D-Analysefenstern (matplotlib)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(
        os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from matplotlib.backend_bases import MouseEvent  # noqa: E402

from moptics.design.examples import achromat  # noqa: E402
from moptics.gui.app import wait_for_result  # noqa: E402
from moptics.gui.main_window import MainWindow  # noqa: E402

pytestmark = pytest.mark.filterwarnings(
    "ignore:constrained_layout not applied")


@pytest.fixture
def win(qtbot):
    w = MainWindow(achromat())
    w.ask = lambda: True
    qtbot.addWidget(w)
    w.show()
    assert wait_for_result(w)
    yield w
    w.calc.wait()


def _event(canvas, name, x, y, **kw):
    ev = MouseEvent(name, canvas, x, y, **kw)
    canvas.callbacks.process(name, ev)


def _width(ax):
    x0, x1 = ax.get_xlim()
    return x1 - x0


def test_alle_2d_fenster_haben_zoom(win):
    from moptics.gui.views import AnalysisDock
    docks = [d for d in win.docks if isinstance(d, AnalysisDock)]
    assert len(docks) >= 4
    for d in docks:
        assert d.zoom.toolbar is not None
        texts = [a.text() for a in d.zoom.toolbar.actions()]
        assert "Alles zeigen" in texts


def test_mausrad_ziehen_doppelklick(win):
    d = win.layout_dock
    d.show()
    d.raise_()
    d.resize(800, 500)
    d.redraw()
    d.canvas.draw()
    ax = d.figure.axes[0]
    w0 = _width(ax)
    cx, cy = ax.transAxes.transform((0.3, 0.5))
    xdata = ax.transData.inverted().transform((cx, cy))[0]
    _event(d.canvas, "scroll_event", cx, cy, step=2)
    assert _width(ax) == pytest.approx(w0 * 0.64, rel=1e-6)
    # Zoom um den Zeiger: Punkt unter dem Zeiger bleibt stehen
    assert ax.transData.inverted().transform((cx, cy))[0] == \
        pytest.approx(xdata, abs=1e-6 * w0)
    # Ziehen verschiebt
    d.canvas.draw()
    x_before = ax.get_xlim()
    w1 = _width(ax)
    _event(d.canvas, "button_press_event", cx, cy, button=1)
    _event(d.canvas, "motion_notify_event", cx + 50, cy)
    _event(d.canvas, "button_release_event", cx + 50, cy, button=1)
    assert ax.get_xlim()[0] < x_before[0]
    assert _width(ax) == pytest.approx(w1, rel=1e-6)
    # Ausschnitt bleibt bei Neuberechnung erhalten
    lim = ax.get_xlim()
    d.redraw()
    ax = d.figure.axes[0]
    assert ax.get_xlim() == pytest.approx(lim)
    # Doppelklick: alles zeigen, danach folgt das Bild wieder dem System
    _event(d.canvas, "button_press_event", cx, cy, button=1, dblclick=True)
    assert not d.zoom.zoomed
    assert _width(ax) == pytest.approx(w0, rel=1e-6)


def test_alles_zeigen_knopf(win):
    d = win.spot_dock
    d.show()
    d.raise_()
    d.redraw()
    d.canvas.draw()
    ax = d.figure.axes[0]
    w0 = _width(ax)
    cx, cy = ax.transAxes.transform((0.5, 0.5))
    _event(d.canvas, "scroll_event", cx, cy, step=-1)
    assert _width(ax) > w0
    act = next(a for a in d.zoom.toolbar.actions()
               if a.text() == "Alles zeigen")
    act.trigger()
    assert _width(ax) == pytest.approx(w0, rel=1e-6)
