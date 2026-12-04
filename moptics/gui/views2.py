"""Weitere Analysefenster: Bildfehler (Verzeichnung, Farbquer- und
Farblängsfehler), Bericht (Systemdaten, Prüfung, Koeffizienten) und
Einzelstrahl.

Gerechnet wird im Arbeitsthread (Verzeichnung, Farbfehler, Koeffizienten
stehen im :class:`AnalysisResult`); nur der Einzelstrahl rechnet beim
Ändern der Eingaben direkt (unter 2 ms).
"""

from __future__ import annotations

import html

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt
from PySide6.QtWidgets import (
    QComboBox, QDockWidget, QDoubleSpinBox, QGridLayout, QLabel,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from ..design import extras, reports
from ..design.i18n import level_text, render
from .i18n import tr
from .views import AnalysisDock, fmt, wavelength_color


class AberrationDock(AnalysisDock):
    """Verzeichnung und Farbquerfehler über dem Feld, Farblängsfehler über
    der Wellenlänge."""

    title = QT_TRANSLATE_NOOP("", "Bildfehler")

    def draw(self, result) -> None:
        fig = self.figure
        cv, fs = result.curves, result.focal
        if cv is None and fs is None:
            ax = fig.add_subplot()
            ax.text(0.5, 0.5, tr("Keine Bildfehlerkurven (afokal oder nur "
                                 "ein Feld auf der Achse)"), ha="center", va="center",
                    transform=ax.transAxes)
            ax.set_axis_off()
            return
        axs = fig.subplots(1, 3)
        ax = axs[0]
        if cv is not None:
            ax.plot(cv.distortion, cv.field, color="black")
            ax.axvline(0.0, color="gray", lw=0.6)
            ax.set_xlabel(tr("Verzeichnung / %"))
            ax.set_ylabel(tr("Feld / {unit}").format(unit=cv.field_unit))
            ax.set_ylim(0, cv.field[-1])
            ax.set_title(tr("Verzeichnung"))
            ax = axs[1]
            for k, lat in enumerate(cv.lateral_color):
                if k == cv.primary:
                    continue
                w = cv.wavelengths[k]
                ax.plot(lat, cv.field, color=wavelength_color(w),
                        label=f"{fmt(w * 1000, 1)} nm")
            ax.axvline(0.0, color="gray", lw=0.6)
            ax.set_xlabel(tr("Δy′ zur Hauptwellenlänge / µm"))
            ax.set_ylim(0, cv.field[-1])
            ax.set_title(tr("Farbquerfehler"))
            if len(cv.wavelengths) > 1:
                ax.legend(fontsize=7)
        else:
            for a in axs[:2]:
                a.set_axis_off()
        ax = axs[2]
        if fs is not None:
            ax.plot(fs.shift, fs.wavelength * 1000.0, color="black")
            for w, s in zip(fs.marks, fs.marks_shift):
                ax.plot([s], [w * 1000.0], "o", color=wavelength_color(w))
            ax.axvline(0.0, color="gray", lw=0.6)
            ax.set_xlabel(tr("Fokuslage Δs′ / µm"))
            ax.set_ylabel("λ / nm")
            ax.set_title(tr("Farblängsfehler (paraxial)"))
        else:
            ax.set_axis_off()
        for a in axs:
            a.grid(True, alpha=0.3)

    def _info_text(self) -> str:
        r = self.result
        if r is None or r.curves is None:
            return ""
        cv = r.curves
        return tr("Verzeichnung am Rand {d} % (Hauptstrahl, reale "
                  "Bildhöhe gegen paraxiale)").format(
                      d=fmt(float(cv.distortion[-1]), 3))


# ---------------------------------------------------------------------------
class ReportDock(QDockWidget):
    """Systemdaten-Bericht, Plausibilitätsprüfung, Koeffizienten des
    Querabweichungspolynoms."""

    title = QT_TRANSLATE_NOOP("", "Bericht")

    def __init__(self, parent=None):
        title = tr(type(self).title)
        super().__init__(title, parent)
        self.title = title
        self.setObjectName("ReportDock")
        self.browser = QTextBrowser()
        self.setWidget(self.browser)
        self.result = None

    def set_busy(self, busy: bool) -> None:
        pass

    def show_result(self, result) -> None:
        self.result = result
        self.browser.setHtml(report_html(result))

    def text(self) -> str:
        return self.browser.toPlainText()


def _e(s) -> str:
    return html.escape(str(s))


def report_html(result) -> str:
    m = result.model
    out = ["<style>td{padding:1px 6px;} th{text-align:left;"
           "padding:1px 6px; background:#eee;}</style>"]
    out.append("<h3>" + tr("Prüfung") + "</h3><ul>")
    colors = {"Fehler": "#b00000", "Warnung": "#a06000", "Hinweis": "#404040"}
    for f in reports.system_check(result):
        out.append(f"<li><span style='color:{colors.get(f.level, '')}'>"
                   f"<b>{_e(level_text(f.level))}:</b></span> {_e(render(f.text))}</li>")
    out.append("</ul>")
    if not m.ok:
        return "".join(out)
    p = reports.prescription(result)
    out.append("<h3>" + tr("Systemdaten") + "</h3><table>")
    for k, v in p["system"]:
        out.append(f"<tr><td>{_e(k)}</td><td>{_e(v)}</td></tr>")
    out.append("</table><h3>" + tr("Flächen") + "</h3><table><tr>")
    heads = [tr("Fläche"), tr("Kommentar"), tr("Typ"), tr("Radius / f′"),
             tr("Dicke"), tr("Glas"), "nd", "νd", tr("Halbdurchm."),
             tr("Konik"), tr("Lösungen")]
    tilted = any(r["tilt"] for r in p["surfaces"])
    if tilted:
        heads.insert(-1, tr("Tilt/Decenter"))
    out += [f"<th>{h}</th>" for h in heads]
    out.append("</tr>")
    for r in p["surfaces"]:
        sd = fmt(r["sd"], 3) + (" U" if r["sd_user"] else "")
        cells = [r["label"], r["comment"], r["kind"], fmt(r["radius"], 4),
                 fmt(r["thickness"], 4), r["glass"], fmt(r["nd"], 5),
                 fmt(r["vd"], 2), sd, fmt(r["conic"], 4), r["solves"]]
        if tilted:
            cells.insert(-1, r["tilt"])
        out.append("<tr>" + "".join(f"<td>{_e(c)}</td>" for c in cells)
                   + "</tr>")
    out.append("</table>")
    gv = p.get("vertices")
    if gv:
        out.append("<h3>" + tr("Global Vertex") + "</h3><p>"
                   + tr("Scheitel und lokale Achsen jeder Fläche im System "
                        "von Fläche 1 (Spalten der Drehmatrix = lokale x-, "
                        "y-, z-Achse).") + "</p><table><tr>")
        out += [f"<th>{h}</th>" for h in (
            tr("Fläche"), "X", "Y", "Z", "x̂", "ŷ", "ẑ")]
        out.append("</tr>")
        for v in gv:
            R = v["R"]
            axes = ["(" + ", ".join(fmt(R[k][j], 4) for k in range(3))
                    + ")" for j in range(3)]
            cells = [v["label"]] + [fmt(x, 4) for x in v["o"]] + axes
            out.append("<tr>" + "".join(f"<td>{_e(c)}</td>"
                                        for c in cells) + "</tr>")
        out.append("</table>")
    co = result.coeffs
    if co is not None:
        out.append("<h3>" + tr("Querabweichungspolynom (Smith)")
                   + "</h3><p>"
                   + tr("Koeffizienten in mm, Pupillenradius {s}, größtes "
                        "Feld {h}, λ = {wl} nm. Ausgleich an der exakten "
                        "Durchrechnung (ohne Strahlzielung).").format(
                            s=fmt(co.s_max, 3, "mm"), h=fmt(co.h_max, 2),
                            wl=fmt(co.wavelength * 1000, 1))
                   + "</p><table>")
        for t, v in co.values.items():
            out.append(f"<tr><td>{t}</td><td>{_e(co.names[t])}</td>"
                       f"<td align='right'>{fmt(v, 5, 'mm')}</td></tr>")
        out.append("</table><p>"
                   + tr("Restfehler der Anpassung {r} (Anteil höherer "
                        "Ordnungen).").format(
                            r=fmt(co.rms_residual * 1000, 2, "µm"))
                   + "</p>")
    return "".join(out)


# ---------------------------------------------------------------------------
class RayDock(QDockWidget):
    """Einzelstrahl mit normierten Koordinaten (Zemax „Single Ray Trace“)."""

    title = QT_TRANSLATE_NOOP("", "Strahl")

    def __init__(self, parent=None):
        title = tr(type(self).title)
        super().__init__(title, parent)
        self.title = title
        self.setObjectName("RayDock")
        w = QWidget()
        lay = QVBoxLayout(w)
        grid = QGridLayout()
        self.inputs = {}
        for c, (key, text, val) in enumerate((
                ("hx", "Hx", 0.0), ("hy", "Hy", 1.0), ("px", "Px", 0.0),
                ("py", "Py", 1.0))):
            b = QDoubleSpinBox()
            b.setRange(-1.0, 1.0)
            b.setSingleStep(0.1)
            b.setDecimals(3)
            b.setValue(val)
            b.valueChanged.connect(self.recompute)
            grid.addWidget(QLabel(text), 0, 2 * c)
            grid.addWidget(b, 0, 2 * c + 1)
            self.inputs[key] = b
        self.wl = QComboBox()
        self.wl.currentIndexChanged.connect(self.recompute)
        grid.addWidget(QLabel("λ"), 0, 8)
        grid.addWidget(self.wl, 0, 9)
        lay.addLayout(grid)
        hint = QLabel(tr("H: Feld bezogen auf das größte Feld, P: Pupille "
                         "bezogen auf ihren Rand (1 = Randstrahl, 0 = "
                         "Hauptstrahl)."))
        hint.setStyleSheet("color: gray;")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [tr("Fläche"), "x / mm", "y / mm", "z / mm", "L", "M", "N",
             tr("Winkel / °")])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table, 1)
        self.status = QLabel("")
        lay.addWidget(self.status)
        self.setWidget(w)
        self.result = None
        self.ray = None
        self._dirty = False
        self.visibilityChanged.connect(self._on_visible)

    def set_busy(self, busy: bool) -> None:
        pass

    def show_result(self, result) -> None:
        self.result = result
        m = result.model
        if m is not None and m.ok:
            cur = self.wl.currentIndex()
            self.wl.blockSignals(True)
            self.wl.clear()
            for w in m.wavelengths:
                self.wl.addItem(f"{fmt(w * 1000, 1)} nm")
            self.wl.setCurrentIndex(cur if 0 <= cur < len(m.wavelengths)
                                    else m.primary)
            self.wl.blockSignals(False)
        if self.isVisible():
            self.recompute()
        else:
            self._dirty = True

    def _on_visible(self, visible: bool) -> None:
        if visible and self._dirty:
            self._dirty = False
            self.recompute()

    def recompute(self, *_) -> None:
        r = self.result
        self.table.setRowCount(0)
        if r is None or not r.model.ok:
            self.status.setText(tr("Kein Rechenmodell."))
            return
        v = {k: b.value() for k, b in self.inputs.items()}
        try:
            ray = extras.single_ray(r.model, v["hx"], v["hy"], v["px"],
                                    v["py"], max(self.wl.currentIndex(), 0),
                                    use_kern=r.engine == "kern")
        except Exception as e:  # noqa: BLE001
            self.status.setText(tr("Strahl: {e}").format(e=e))
            return
        self.ray = ray
        for row in ray.rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            vals = [row.label, fmt(row.x, 4), fmt(row.y, 4),
                    fmt(row.z, 4), fmt(row.L, 6), fmt(row.M, 6),
                    fmt(row.N, 6), fmt(row.angle, 3)]
            for c, t in enumerate(vals):
                it = QTableWidgetItem(t)
                if c:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(i, c, it)
        self.table.resizeColumnsToContents()
        unit = "mrad" if r.model.doc_system.afocal else "mm"
        img = ("" if not ray.ok else
               tr("; Bild x = {x}, y = {y}").format(
                   x=fmt(ray.image[0], 4, unit),
                   y=fmt(ray.image[1], 4, unit)))
        self.status.setText(f"{ray.status}{img}")


__all__ = ["AberrationDock", "RayDock", "ReportDock", "report_html"]
