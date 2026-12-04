"""Zoomen und Verschieben in den matplotlib-Fenstern (2D-Analysen).

Einheitlich für alle Fenster mit Figur:

- Mausrad zoomt um den Mauszeiger (im Diagramm unter dem Zeiger),
- Ziehen mit der linken Maustaste verschiebt,
- Doppelklick oder Knopf „Alles zeigen“ setzt den Ausschnitt zurück,
- dazu eine schmale matplotlib-Werkzeugleiste (Lupe für ein Rechteck,
  Verschieben, Bild speichern).

Ein gewählter Ausschnitt bleibt erhalten, wenn das Fenster nach einer
Änderung im Lens Data Editor neu zeichnet (gleiche Zahl Diagramme); „Alles
zeigen“ gibt ihn wieder frei.
"""

from __future__ import annotations

from matplotlib.backends.backend_qtagg import NavigationToolbar2QT
from PySide6.QtCore import QSize

from .i18n import tr

ZOOM_STEP = 0.8          # Faktor je Rastung des Mausrads


class PlotToolbar(NavigationToolbar2QT):
    """Werkzeugleiste ohne Vor/Zurück (der Verlauf gilt nach dem Neuzeichnen
    nicht mehr) und mit „Alles zeigen“ statt „Home“."""

    toolitems = [t for t in NavigationToolbar2QT.toolitems
                 if t[0] in ("Pan", "Zoom", "Save", None)]

    def __init__(self, canvas, parent, zoom: "PlotZoom"):
        self._zoom_ctl = zoom
        super().__init__(canvas, parent, coordinates=True)
        self.setIconSize(QSize(16, 16))
        a = self.addAction(tr("Alles zeigen"), zoom.reset)
        a.setToolTip(tr("Ganzen Bereich zeigen (auch Doppelklick)"))
        self.insertAction(self.actions()[0], a)
        tips = {"pan": tr("Verschieben mit der Maus (auch ohne diesen "
                          "Knopf: links ziehen)"),
                "zoom": tr("Rechteck aufziehen und hineinzoomen "
                           "(Mausrad zoomt um den Zeiger)")}
        for key, tip in tips.items():
            if key in self._actions:
                self._actions[key].setToolTip(tip)

    def home(self, *args):              # Taste „h“
        self._zoom_ctl.reset()

    def release_zoom(self, event):
        super().release_zoom(event)
        self._zoom_ctl.zoomed = True

    def release_pan(self, event):
        super().release_pan(event)
        self._zoom_ctl.zoomed = True


class PlotZoom:
    """Mausrad, Ziehen und Doppelklick für eine Figur."""

    def __init__(self, canvas, figure, parent=None, toolbar: bool = True):
        self.canvas = canvas
        self.figure = figure
        self.home: list = []             # (xlim, ylim) je Diagramm
        self.zoomed = False
        self._drag = None
        self.toolbar = PlotToolbar(canvas, parent, self) if toolbar else None
        canvas.mpl_connect("scroll_event", self._scroll)
        canvas.mpl_connect("button_press_event", self._press)
        canvas.mpl_connect("motion_notify_event", self._motion)
        canvas.mpl_connect("button_release_event", self._release)

    # --- Zustand rund ums Neuzeichnen --------------------------------------
    def _axes(self):
        return [ax for ax in self.figure.axes if ax.get_navigate()]

    def _limits(self):
        return [(ax.get_xlim(), ax.get_ylim()) for ax in self._axes()]

    def save(self):
        """Vor dem Neuzeichnen: gewählter Ausschnitt (oder None)."""
        return self._limits() if self.zoomed else None

    def after_redraw(self, saved) -> None:
        """Nach dem Neuzeichnen: Vollbild merken, Ausschnitt wiederholen."""
        self.home = self._limits()
        axes = self._axes()
        if saved is not None and len(saved) == len(axes):
            for ax, (xl, yl) in zip(axes, saved):
                ax.set_xlim(xl)
                ax.set_ylim(yl)
        else:
            self.zoomed = False

    def reset(self) -> None:
        """Alles zeigen."""
        self.zoomed = False
        axes = self._axes()
        if len(self.home) == len(axes):
            for ax, (xl, yl) in zip(axes, self.home):
                ax.set_xlim(xl)
                ax.set_ylim(yl)
        else:
            for ax in axes:
                ax.relim()
                ax.autoscale()
        self.canvas.draw_idle()

    # --- Maus --------------------------------------------------------------
    def _busy(self) -> bool:
        return self.toolbar is not None and bool(self.toolbar.mode)

    def _scroll(self, ev) -> None:
        ax = ev.inaxes
        if ax is None or not ax.get_navigate() or ev.xdata is None:
            return
        f = ZOOM_STEP ** ev.step
        x, y = ev.xdata, ev.ydata
        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        ax.set_xlim(x + (x0 - x) * f, x + (x1 - x) * f)
        ax.set_ylim(y + (y0 - y) * f, y + (y1 - y) * f)
        self.zoomed = True
        self.canvas.draw_idle()

    def _press(self, ev) -> None:
        if ev.dblclick and ev.button == 1:
            self._drag = None
            self.reset()
            return
        ax = ev.inaxes
        if ev.button != 1 or ax is None or not ax.get_navigate() or \
                self._busy():
            return
        self._drag = (ax, ev.x, ev.y, ax.get_xlim(), ax.get_ylim(),
                      ax.transData.inverted().frozen())

    def _motion(self, ev) -> None:
        if self._drag is None or ev.x is None:
            return
        ax, px, py, xl, yl, inv = self._drag
        (ax0, ay0), (bx0, by0) = inv.transform([(px, py), (ev.x, ev.y)])
        dx, dy = ax0 - bx0, ay0 - by0
        ax.set_xlim(xl[0] + dx, xl[1] + dx)
        ax.set_ylim(yl[0] + dy, yl[1] + dy)
        self.zoomed = True
        self.canvas.draw_idle()

    def _release(self, ev) -> None:
        self._drag = None


__all__ = ["PlotToolbar", "PlotZoom"]
