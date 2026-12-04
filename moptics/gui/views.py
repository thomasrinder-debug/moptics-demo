"""Analysefenster: Layout, Spotdiagramm, Ray Fan, Kenngrößen.

Gezeichnet wird nur im GUI-Thread auf eine eigene ``Figure`` (ohne
pyplot). Unsichtbare Fenster zeichnen erst, wenn sie sichtbar werden.
"""

from __future__ import annotations

import math
import warnings

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Polygon
from matplotlib.ticker import ScalarFormatter
from PySide6.QtCore import QT_TRANSLATE_NOOP
from PySide6.QtWidgets import (
    QDockWidget, QLabel, QTextBrowser, QVBoxLayout, QWidget,
)

from ..design import i18n as dt
from ..design import reports
from .i18n import tr

# Bei zusammengeklappten oder noch unsichtbaren Fenstern meldet matplotlib
# das bei jedem Zeichnen; harmlos.
warnings.filterwarnings("ignore", message="constrained_layout not applied")

FIELD_COLORS = ["#1f77b4", "#2ca02c", "#d62728", "#9467bd", "#ff7f0e",
                "#8c564b", "#e377c2", "#17becf", "#bcbd22", "#7f7f7f",
                "#393b79", "#637939"]


def wavelength_color(wl_um: float) -> str:
    """Farbe einer Wellenlänge (sichtbar grob nach Spektralfarbe)."""
    w = wl_um * 1000.0
    if w < 440:
        return "#7a00c8"
    if w < 490:
        return "#0050ff"
    if w < 510:
        return "#00b0b0"
    if w < 580:
        return "#20a020"
    if w < 600:
        return "#d0a000"
    if w < 640:
        return "#ff6a00"
    return "#d00000"


def fmt(x: float, digits: int = 4, unit: str = "") -> str:
    """Zahl mit ``digits`` Nachkommastellen in der Schreibweise der Sprache
    (Deutsch Komma, Englisch Punkt); unendlich als ∞, nicht berechnet
    als –."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    return dt.fixed(x, digits, unit)


class DecimalFormatter(ScalarFormatter):
    """Achsbeschriftung matplotlib mit dem Dezimalzeichen der Sprache."""

    def __call__(self, x, pos=None):
        return dt.decimal(super().__call__(x, pos))

    def get_offset(self):
        s = super().get_offset()
        return s.replace(".", ",") if dt.language() == "de" else s


def localize_axes(figure) -> None:
    """Alle linearen Achsen einer Figur auf :class:`DecimalFormatter`."""
    for ax in figure.axes:
        for axis in (ax.xaxis, ax.yaxis):
            if isinstance(axis.get_major_formatter(), ScalarFormatter):
                axis.set_major_formatter(DecimalFormatter())


def _grating_ticks(ax, z, y, d: float) -> None:
    """Gitter im Schnitt: kurze Striche quer über die Fläche (violett)."""
    for j in range(1, len(z) - 1, 2):
        tz, ty = z[j + 1] - z[j - 1], y[j + 1] - y[j - 1]
        tl = math.hypot(tz, ty) or 1.0
        nz, ny = -ty / tl, tz / tl                  # Normale im Schnitt
        ax.plot([z[j] - d * nz, z[j] + d * nz], [y[j] - d * ny, y[j] + d * ny],
                color="#7030a0", lw=0.8, zorder=4)


def _field_label(model, f: float) -> str:
    if model.infinite:
        return fmt(f, 1, "°")
    return fmt(f, 2, "mm")


class AnalysisDock(QDockWidget):
    """Dock mit matplotlib-Figur und Hinweiszeile."""

    title = QT_TRANSLATE_NOOP("", "Analyse")

    def __init__(self, parent=None):
        title = tr(type(self).title)
        super().__init__(title, parent)
        self.title = title
        self.setObjectName(type(self).__name__)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 2, 2, 2)
        self.figure = Figure(figsize=(6, 4), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.info = QLabel("")
        self.info.setStyleSheet("color: gray;")
        from .plot_zoom import PlotZoom
        self.zoom = PlotZoom(self.canvas, self.figure, w)
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.zoom.toolbar)
        lay.addWidget(self.info)
        self.setWidget(w)
        self.result = None
        self._dirty = False
        self.highlight = None
        self.visibilityChanged.connect(self._on_visible)

    def set_busy(self, busy: bool) -> None:
        self.info.setText(tr("rechnet …") if busy else self._info_text())

    def _info_text(self) -> str:
        return ""

    def show_result(self, result) -> None:
        self.result = result
        if self.isVisible():
            self.redraw()
        else:
            self._dirty = True

    def _on_visible(self, visible: bool) -> None:
        if visible and self._dirty:
            self.redraw()

    def redraw(self) -> None:
        self._dirty = False
        saved = self.zoom.save()
        self.figure.clear()
        if self.result is not None and self.result.model.ok:
            try:
                self.draw(self.result)
            except Exception as e:  # noqa: BLE001
                ax = self.figure.add_subplot()
                ax.text(0.5, 0.5,
                        tr("Zeichnen fehlgeschlagen:\n{e}").format(e=e),
                        ha="center", va="center", transform=ax.transAxes)
                ax.set_axis_off()
        else:
            ax = self.figure.add_subplot()
            ax.text(0.5, 0.5, tr("Kein Rechenmodell (Fehler im System)"),
                    ha="center", va="center", transform=ax.transAxes)
            ax.set_axis_off()
        localize_axes(self.figure)
        self.zoom.after_redraw(saved)
        self.canvas.draw_idle()
        self.info.setText(self._info_text())

    def draw(self, result) -> None:  # pragma: no cover - überschrieben
        raise NotImplementedError


# ---------------------------------------------------------------------------
class LayoutDock(AnalysisDock):
    """2D-Layout als Schnitt in der globalen y-z- oder x-z-Ebene (System
    von OBJ). Bei gekippten Systemen ist das die Projektion des Systems wie
    im Zemax-3D-Layout von der Seite; Coordinate Breaks werden nicht
    gezeichnet, Spiegel kräftig mit angedeuteter Rückseite."""

    title = QT_TRANSLATE_NOOP("", "Layout")

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QComboBox, QHBoxLayout
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Schnitt:")))
        self.plane = QComboBox()
        self.plane.addItem(tr("y-z (von der Seite)"), "YZ")
        self.plane.addItem(tr("x-z (von oben)"), "XZ")
        self.plane.currentIndexChanged.connect(lambda *_: self.redraw())
        row.addWidget(self.plane)
        row.addStretch(1)
        self.widget().layout().insertLayout(0, row)

    def draw(self, result) -> None:
        lay = result.layout
        ax = self.figure.add_subplot()
        if lay is None:
            ax.set_axis_off()
            return
        xz = self.plane.currentData() == "XZ"
        k = 0 if xz else 1                   # Spalte für die Hochachse

        def prof(sh):
            if sh.yz is None:                # alte Ergebnisse ohne Lage
                return sh.z, sh.y
            pts = sh.xz if xz else sh.yz
            return pts[:, 2], pts[:, k]

        shapes = [sh for sh in lay.surfaces if not sh.coordbrk]
        # Linsenkörper zwischen Flächen mit Glas dahinter
        for a, b in zip(shapes[:-1], shapes[1:]):
            if a.glass_after:
                za, ya = prof(a)
                zb, yb = prof(b)
                pts = np.vstack([np.column_stack([za, ya]),
                                 np.column_stack([zb, yb])[::-1]])
                ax.add_patch(Polygon(pts, closed=True, fc="#c9d9ee",
                                     ec="none", alpha=0.8, zorder=1))
                for j in (0, -1):           # Linsenrand oben und unten
                    ax.plot([za[j], zb[j]], [ya[j], yb[j]],
                            color="black", lw=0.9, zorder=3)
        allz = np.concatenate([prof(sh)[0] for sh in shapes])
        span = max(float(np.nanmax(allz) - np.nanmin(allz)), 1e-9)
        min_gap = 0.025 * span
        placed: list = []
        for i_s, s in enumerate(shapes):
            z, y = prof(s)
            color = "red" if self.highlight == s.index else "black"
            lw = 2.0 if self.highlight == s.index else 0.9
            special = getattr(s, "kind", "STANDARD")
            if special == "GRATING":                 # Gitter: Querstriche
                length = math.hypot(z[-1] - z[0], y[-1] - y[0])
                _grating_ticks(ax, z, y, min(0.012 * span, 0.08 * length))
            if special == "ABCD":                    # Black Box
                ax.plot(z, y, color="#7030a0", lw=lw * 3.0, alpha=0.6,
                        solid_capstyle="butt", zorder=3)
                ax.annotate("ABCD", (z[-1], y[-1]), xytext=(0, 4),
                            textcoords="offset points", ha="center",
                            va="bottom", fontsize=7, color="#7030a0")
            elif s.paraxial:
                ax.annotate("", xy=(z[-1], y[-1]), xytext=(z[0], y[0]),
                            arrowprops=dict(arrowstyle="<->", color=color,
                                            lw=lw))
            elif s.mirror:
                ax.plot(z, y, color=color, lw=lw * 2.0, zorder=3)
                if s.axis is not None:       # Rückseite: schräge Striche
                    tz, ty = z[-1] - z[0], y[-1] - y[0]
                    tl = math.hypot(tz, ty) or 1.0
                    nz = (s.axis[2] + tz / tl) / math.sqrt(2)
                    ny = (s.axis[k] + ty / tl) / math.sqrt(2)
                    d = 0.02 * span
                    for j in range(0, len(z), 3):
                        ax.plot([z[j], z[j] + d * nz],
                                [y[j], y[j] + d * ny], color="gray",
                                lw=0.6, zorder=2)
            elif s.is_stop:
                ax.plot(z, y, color=color, lw=0.5, ls=":", zorder=3)
                for j, sgn in ((-1, 1.25), (0, 1.25)):
                    zc = z[len(z) // 2]
                    yc = y[len(y) // 2]
                    ax.plot([z[j], zc + sgn * (z[j] - zc)],
                            [y[j], yc + sgn * (y[j] - yc)],
                            color=color, lw=2.5, zorder=3)
            elif s.index in (0, len(lay.surfaces) - 1) or s.glass_after or (
                    i_s > 0 and shapes[i_s - 1].glass_after):
                ax.plot(z, y, color=color, lw=lw, zorder=3)
            else:
                ax.plot(z, y, color=color, lw=lw * 0.6, ls=":",
                        zorder=3)
            zc, yc = z[0], y[0]
            if all(math.hypot(zc - a, yc - b) >= min_gap for a, b in placed)                     or s.index == len(lay.surfaces) - 1:
                ax.text(zc, yc, " " + s.label, ha="left", va="top",
                        fontsize=7, color="dimgray")
                placed.append((zc, yc))
        for kk, rp in enumerate(lay.rays):
            c = FIELD_COLORS[rp.field_index % len(FIELD_COLORS)]
            h = rp.x if (xz and rp.x is not None) else rp.y
            ax.plot(rp.z, h, color=c, lw=0.7, zorder=2,
                    label=_field_label(result.model, lay.fields[kk]))
        handles, labels = ax.get_legend_handles_labels()
        seen = {}
        for h, l in zip(handles, labels):
            seen.setdefault(l, h)
        if seen:
            ax.legend(seen.values(), seen.keys(), fontsize=7, loc="best",
                      title=tr("Feld"), title_fontsize=7)
        ax.set_aspect("equal", adjustable="datalim")
        ax.set_xlabel("z / mm")
        ax.set_ylabel("x / mm" if xz else "y / mm")
        ax.grid(True, lw=0.3)
        ax.set_title(result.model.system.name, fontsize=9)

    def _info_text(self) -> str:
        if self.result is None or self.result.layout is None:
            return ""
        lost = sum(int((~r.ok).sum()) for r in self.result.layout.rays)
        return (tr("Strahlen verloren: {n}").format(n=lost)
                if lost else "")


# ---------------------------------------------------------------------------
# Bezug des Spotdiagramms (Wert aus moptics.design.analyses)
QT_TRANSLATE_NOOP("", "Schwerpunkt")


def _length_scale(values, unit):
    """Einheit für die Anzeige: µm statt mm bei kleinen Werten."""
    if unit == "mm":
        v = np.nanmax(np.abs(values)) if np.size(values) else 0.0
        if not np.isfinite(v) or v < 1.0:
            return 1000.0, "µm"
    return 1.0, unit


class SpotDock(AnalysisDock):
    title = QT_TRANSLATE_NOOP("", "Spotdiagramm")

    def draw(self, result) -> None:
        sp = result.spot
        if sp is None:
            return
        n = len(sp.fields)
        cols = min(n, 3)
        rows = math.ceil(n / cols)
        allv = np.concatenate([np.concatenate([x, y]) for f in sp.fields
                               for x, y in f.points] or [np.zeros(1)])
        k, unit = _length_scale(allv[np.isfinite(allv)], sp.unit)
        lim = np.nanmax(np.abs(allv)) * k if np.isfinite(allv).any() else 1
        lim = 1.1 * max(lim, sp.airy_radius * k if np.isfinite(
            sp.airy_radius) else 0.0, 1e-9)
        for i, f in enumerate(sp.fields):
            ax = self.figure.add_subplot(rows, cols, i + 1)
            for w, (x, y) in enumerate(f.points):
                ax.plot(x * k, y * k, ".", ms=2.0,
                        color=wavelength_color(sp.wavelengths[w]),
                        label=fmt(sp.wavelengths[w] * 1000, 1, "nm"))
            if np.isfinite(sp.airy_radius):
                ax.add_patch(Circle((0, 0), sp.airy_radius * k, fill=False,
                                    color="black", lw=0.6))
            ax.set_xlim(-lim, lim)
            ax.set_ylim(-lim, lim)
            ax.set_aspect("equal")
            ax.tick_params(labelsize=7)
            ax.set_title(tr("Feld {n}: {f}").format(
                n=i + 1, f=_field_label(result.model, f.field))
                + f"\nRMS {fmt(f.rms * k, 2)} · GEO {fmt(f.geo * k, 2)}"
                f" {unit}", fontsize=8)
            ax.grid(True, lw=0.3)
            if i == 0:
                ax.legend(fontsize=6, markerscale=3, loc="upper right")
        self.figure.suptitle(
            tr("Spotdiagramm, Bezug {ref}, Achsen in {unit}").format(
                ref=(dt.render(sp.reference) if isinstance(sp.reference, dt.Msg)
                     else tr(sp.reference)), unit=unit)
            + (tr(", Kreis = Airy-Radius")
               if np.isfinite(sp.airy_radius) else ""),
            fontsize=9)

    def _info_text(self) -> str:
        if self.result is None or self.result.spot is None:
            return ""
        parts = [tr("Feld {n}: {ok}/{total} Strahlen").format(
                     n=i + 1, ok=f.n_ok, total=f.n_total)
                 for i, f in enumerate(self.result.spot.fields)
                 if f.n_ok < f.n_total]
        return "; ".join(parts)


# ---------------------------------------------------------------------------
class FanDock(AnalysisDock):
    title = QT_TRANSLATE_NOOP("", "Ray Fan")

    def draw(self, result) -> None:
        fan = result.fan
        if fan is None:
            return
        n = len(fan.fields)
        allv = np.concatenate([np.concatenate(f.ey + f.ex)
                               for f in fan.fields])
        k, unit = _length_scale(allv[np.isfinite(allv)], fan.unit)
        lim = 1.1 * (np.nanmax(np.abs(allv)) * k
                     if np.isfinite(allv).any() else 1.0)
        lim = max(lim, 1e-9)
        for i, f in enumerate(fan.fields):
            for j, (curves, name, ax_label) in enumerate(
                    ((f.ey, tr("tangential"), "e_y"),
                     (f.ex, tr("sagittal"), "e_x"))):
                ax = self.figure.add_subplot(n, 2, 2 * i + j + 1)
                for w, e in enumerate(curves):
                    ax.plot(f.pupil, np.asarray(e) * k,
                            color=wavelength_color(fan.wavelengths[w]),
                            lw=1.0)
                ax.axhline(0, color="black", lw=0.5)
                ax.axvline(0, color="black", lw=0.5)
                ax.set_ylim(-lim, lim)
                ax.set_xlim(-1, 1)
                ax.tick_params(labelsize=6)
                ax.grid(True, lw=0.3)
                if i == 0:
                    ax.set_title(tr("{name}: {e} über {p}").format(
                        name=name, e=ax_label,
                        p="P_y" if j == 0 else "P_x"), fontsize=8)
                if j == 0:
                    ax.set_ylabel(_field_label(result.model, f.field),
                                  fontsize=7)
        self.figure.suptitle(
            tr("Ray Fan, Bezug Hauptstrahl der Hauptwellenlänge, "
               "Achsen in {unit}").format(unit=unit), fontsize=9)


# ---------------------------------------------------------------------------
class CharacteristicsDock(QDockWidget):
    """Kenngrößen nach DIN 1335 als Tabelle (Text, kein matplotlib)."""

    title = QT_TRANSLATE_NOOP("", "Kenngrößen")

    def __init__(self, parent=None):
        title = tr(type(self).title)
        super().__init__(title, parent)
        self.title = title
        self.setObjectName("CharacteristicsDock")
        self.browser = QTextBrowser()
        self.setWidget(self.browser)
        self.result = None

    def set_busy(self, busy: bool) -> None:
        pass

    def show_result(self, result) -> None:
        self.result = result
        self.browser.setHtml(characteristics_html(result))

    def text(self) -> str:
        return self.browser.toPlainText()


def characteristics_html(result) -> str:
    m = result.model
    c = m.characteristics if m is not None else None
    if c is None:
        return "<p><b>" + tr("Keine Kenngrößen.") + "</b> " + "<br>".join(
            str(i) for i in result.issues) + "</p>"
    A, B, C, D = c.matrix_din.ravel()
    wl = m.wavelengths[m.primary]
    afocal = c.afocal
    rows = []

    def row(name, sym, val):
        rows.append(f"<tr><td>{name}</td><td><i>{sym}</i></td>"
                    f"<td align='right'>{val}</td></tr>")

    row(tr("Bildseitige Brennweite"), "f′", fmt(c.f_prime, 4, "mm"))
    row(tr("Objektseitige Brennweite"), "f", fmt(c.f, 4, "mm"))
    row(tr("Brennpunkt objektseitig"), "s<sub>EF</sub>", fmt(c.s_EF, 4, "mm"))
    row(tr("Brennpunkt bildseitig"), "s<sub>AF′</sub>", fmt(c.s_AF, 4, "mm"))
    row(tr("Hauptpunkt objektseitig"), "s<sub>EH</sub>", fmt(c.s_EH, 4, "mm"))
    row(tr("Hauptpunkt bildseitig"), "s<sub>AH′</sub>", fmt(c.s_AH, 4, "mm"))
    if afocal:
        row(tr("Winkelvergrößerung"), "Γ", fmt(c.angular_magnification, 4))
    row(tr("Eintrittspupille Ø"), "D<sub>EP</sub>", fmt(c.d_ep, 4, "mm"))
    row(tr("Eintrittspupille Lage (ab Fläche 0)"), "z<sub>EP</sub>",
        fmt(c.z_ep, 4, "mm"))
    row(tr("Austrittspupille Ø"), "D<sub>AP</sub>", fmt(c.d_xp, 4, "mm"))
    row(tr("Austrittspupille Lage (ab Fläche 0)"), "z<sub>AP</sub>",
        fmt(c.z_xp, 4, "mm"))
    row(tr("Blendenradius (Fläche {n})").format(n=c.stop), "r<sub>B</sub>",
        fmt(c.stop_radius, 4, "mm"))
    if not afocal:
        row(tr("Blendenzahl (∞)"), "k", fmt(c.f_number, 3))
        row(tr("Wirksame Blendenzahl"), "k<sub>w</sub>",
            fmt(c.working_f_number, 3))
        if math.isfinite(c.working_f_number):
            airy = 1.22 * wl * abs(c.working_f_number)
            row(tr("Airy-Radius"), dt.decimal("1.22") + " λ k<sub>w</sub>",
                fmt(airy, 2, "µm"))
    row(tr("Numerische Apertur objektseitig"), "NA", fmt(c.na_object, 4))
    row(tr("Numerische Apertur bildseitig"), "NA′", fmt(c.na_image, 4))
    bl = reports.build_length(m)
    if bl is not None:
        row(tr("Baulänge Fläche 1 bis Bild"), "L", fmt(bl, 3, "mm"))
    head = ("<p><b>" + tr("Afokales System") + "</b> "
            + tr("(C ≈ 0): Brennweiten und Brennpunkte sind unendlich.")
            + "</p>" if afocal else "")
    matrix = (
        "<p><b>" + tr("Systemmatrix nach DIN 1335") + "</b> "
        + tr("(erste bis letzte wirksame Fläche, λ = {wl})").format(
            wl=fmt(wl * 1000, 1, "nm")) + "</p>"
        "<table cellpadding='4' style='font-family: monospace'>"
        f"<tr><td>A = {fmt(A, 6)}</td><td>B = {fmt(B, 6)} mm</td></tr>"
        f"<tr><td>C = {fmt(C, 8)} 1/mm</td><td>D = {fmt(D, 6)}</td></tr>"
        "</table>")
    engine = (tr("Rust-Kern") if c.engine == "kern" else
              tr("numpy (Kern nicht gebaut)"))
    return (head + "<table cellpadding='3'>" + "".join(rows) + "</table>"
            + matrix + "<p style='color: gray'>"
            + tr("Gerechnet mit {engine}.").format(engine=engine) + "</p>")


__all__ = ["AnalysisDock", "CharacteristicsDock", "DecimalFormatter",
           "FanDock", "LayoutDock", "SpotDock", "characteristics_html", "fmt",
           "localize_axes"]
