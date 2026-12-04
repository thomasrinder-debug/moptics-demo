"""3D-Ansicht (Zemax „3D Layout“ und „Shaded Model“) mit PyVista/VTK.

Die Szene (Flächen, Linsenkörper, Strahlen) rechnet
:mod:`moptics.design.scene3d` ohne Qt; hier wird sie gezeichnet:
schattiert (Glas durchscheinend, Spiegel undurchsichtig) oder als
Drahtmodell, Strahlen je Feld oder Wellenlänge farbig. Maus: links drehen,
Mausrad zoomen, Umschalt+links bzw. mittlere Taste verschieben.

PyVista und pyvistaqt sind optional (Extra ``gui3d``); ohne sie ist der
Menüpunkt grau. Ohne Bildschirm (``QT_QPA_PLATFORM=offscreen``, Tests)
rendert das Fenster mit einem unsichtbaren Plotter in ein Bild.

``figure`` (Plotly) bleibt für den HTML-Export (drehbar im Browser,
Moodle).
"""

from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDockWidget, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter,
    QVBoxLayout, QWidget,
)

from ..design import i18n as dt
from ..design import scene3d
from ..plotting import wavelength_to_rgb
from .i18n import tr
from .views import FIELD_COLORS, _field_label

os.environ.setdefault("QT_API", "pyside6")

GLASS_COLOR = "#7fb3e0"
MIRROR_COLOR = "#b4b8c0"
GRATING_COLOR = "#7030a0"       # Gitterstriche
ABCD_COLOR = "#b98ad8"          # ABCD-Fläche (Black Box)
IMAGE_COLOR = "#909090"
DUMMY_COLOR = "#c8c8c8"
EDGE_COLOR = "#202020"
WIRE_COLOR = "#404040"

# Standardansichten: Richtung vom Ziel zur Kamera und „oben“. Ansicht x
# wie Zemax: +z rechts, +y oben, +x in die Seite hinein.
VIEWS = {
    "x": ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "y": ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0)),
    "z": ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    "iso": ((-1.0, 0.7, -0.55), (0.0, 1.0, 0.0)),
}

_AVAILABLE: bool | None = None


def available() -> bool:
    """Sind PyVista und pyvistaqt installiert?"""
    global _AVAILABLE
    if _AVAILABLE is None:
        try:
            import pyvista  # noqa: F401
            import pyvistaqt  # noqa: F401
            _AVAILABLE = True
        except Exception:  # noqa: BLE001 - auch VTK-DLL-Fehler
            _AVAILABLE = False
    return _AVAILABLE


def unavailable_hint() -> str:
    return tr("Die 3D-Ansicht braucht PyVista: pip install pyvista "
              "pyvistaqt (Extra gui3d).")


# ---------------------------------------------------------------------------
# Zeichnen (ohne Qt, jeder pyvista-Plotter)
# ---------------------------------------------------------------------------
class ViewOptions:
    """Darstellung: ``mode`` ``"shaded"`` oder ``"wire"``, ``edges``
    (Flächenränder), ``color_by`` ``"field"`` oder ``"wave"``,
    ``parallel`` (Parallelprojektion)."""

    def __init__(self, mode="shaded", edges=True, color_by="field",
                 parallel=False):
        self.mode = mode
        self.edges = edges
        self.color_by = color_by
        self.parallel = parallel


def _grid(pts):
    import pyvista as pv
    return pv.StructuredGrid(pts[..., 0], pts[..., 1], pts[..., 2])


def _polylines(paths):
    import pyvista as pv
    pts = np.concatenate(paths)
    cells = []
    k = 0
    for p in paths:
        cells.append([len(p)] + list(range(k, k + len(p))))
        k += len(p)
    return pv.PolyData(pts, lines=np.concatenate(cells))


def ray_color(scene, bundle, color_by: str):
    if color_by == "wave":
        wl = scene.wavelengths[bundle.wave_index]
        rgb = np.ravel(wavelength_to_rgb(float(wl)))[:3]
        return tuple(float(c) for c in rgb)
    return FIELD_COLORS[bundle.field_index % len(FIELD_COLORS)]


def ray_label(scene, bundle, color_by: str, model=None) -> str:
    if color_by == "wave":
        return dt.fixed(scene.wavelengths[bundle.wave_index], 4, "µm")
    f = scene.fields[bundle.field_index]
    if model is not None:
        return _field_label(model, f)
    return dt.decimal(f"{f:g}")


def scene_items(scene, opts: ViewOptions):
    """Was gezeichnet wird: Liste (Art, Gitter/Polylinien als numpy,
    Stil). Art: ``"face"``, ``"part"``, ``"edge"``, ``"rays"``. Ohne
    pyvista prüfbar."""
    st = scene.settings
    wire = opts.mode == "wire"
    n_rho, n_phi = (5, 24) if wire else (st.n_rho, st.n_phi)
    in_body = {}
    for b in scene.bodies:
        in_body[b.front] = b
        if b.back is not None:
            in_body[b.back] = b
    items = []
    for k, s in enumerate(scene.surfaces):
        g = scene3d.surface_grid(s, n_rho, n_phi, st.section)
        if s.kind == "ABCD":
            style = dict(color=ABCD_COLOR, opacity=0.5, specular=0.0)
        elif s.mirror:
            style = dict(color=MIRROR_COLOR, opacity=1.0, specular=0.6)
        elif k in in_body:
            style = dict(color=GLASS_COLOR, opacity=0.45, specular=0.4)
        elif s.is_image:
            style = dict(color=IMAGE_COLOR, opacity=0.35, specular=0.0)
        else:
            style = dict(color=DUMMY_COLOR, opacity=0.15, specular=0.0)
        items.append(("face", g, style, s.label))
        if s.kind == "GRATING":                 # Striche des Gitters
            items.append(("lines", scene3d.grating_lines(s),
                          dict(color=GRATING_COLOR), s.label))
        if opts.edges or wire:
            items.append(("edge", g[-1], {}, s.label))
    for b in scene.bodies:
        f = scene.surfaces[b.front]
        color = MIRROR_COLOR if b.back is None else GLASS_COLOR
        opac = 1.0 if b.back is None else 0.45
        for part in scene3d.body_parts(scene, b, n_rho, n_phi):
            items.append(("part", part, dict(color=color, opacity=opac,
                                             specular=0.3), f.label))
            if opts.edges or wire:
                items.append(("edge", part[-1], {}, f.label))
    for bundle in scene.rays:
        if bundle.paths:
            items.append(("rays", bundle.paths, dict(
                color=ray_color(scene, bundle, opts.color_by)), bundle))
    return items


def populate(plotter, scene, opts: ViewOptions, model=None) -> None:
    """Szene in einen pyvista-Plotter zeichnen (QtInteractor oder
    unsichtbarer Plotter)."""
    wire = opts.mode == "wire"
    legend = {}
    for kind, data, style, tag in scene_items(scene, opts):
        if kind in ("face", "part"):
            mesh = _grid(data)
            if wire:
                if kind == "face":
                    plotter.add_mesh(mesh, style="wireframe",
                                     color=WIRE_COLOR, line_width=0.6,
                                     opacity=0.5)
                continue
            plotter.add_mesh(mesh.extract_surface(algorithm=None), color=style["color"],
                             opacity=style["opacity"], smooth_shading=True,
                             specular=style["specular"], specular_power=30)
        elif kind == "edge":
            plotter.add_mesh(_polylines([data]), color=EDGE_COLOR,
                             line_width=1.5)
        elif kind == "lines":
            if data:
                plotter.add_mesh(_polylines(data), color=style["color"],
                                 line_width=1.2)
        elif kind == "rays":
            plotter.add_mesh(_polylines(data), color=style["color"],
                             line_width=1.4)
            label = ray_label(scene, tag, opts.color_by, model)
            legend.setdefault(label, style["color"])
    if len(legend) > 0:
        plotter.add_legend([[k, v] for k, v in legend.items()],
                           bcolor="white", border=False,
                           size=(0.12, min(0.03 * len(legend), 0.4)),
                           loc="upper right", face="line")
    if opts.parallel:
        plotter.enable_parallel_projection()
    else:
        plotter.disable_parallel_projection()


def set_view(plotter, name: str) -> None:
    vec, up = VIEWS[name]
    plotter.view_vector(vec, viewup=up)
    plotter.reset_camera()


def render_png(scene, path: str, opts: ViewOptions | None = None,
               view: str = "iso", size=(1200, 800), model=None) -> str:
    """Szene ohne Fenster als PNG speichern."""
    import pyvista as pv
    opts = opts or ViewOptions()
    pl = pv.Plotter(off_screen=True, window_size=list(size))
    pl.set_background("white")
    pl.enable_depth_peeling()
    pl.add_axes(xlabel="x", ylabel="y", zlabel="z")
    populate(pl, scene, opts, model)
    set_view(pl, view)
    pl.screenshot(path)
    pl.close()
    return path


# ---------------------------------------------------------------------------
# Zeichenfläche: interaktiv (QtInteractor) oder als Bild (ohne Bildschirm)
# ---------------------------------------------------------------------------
class _ImageCanvas(QLabel):
    """Unsichtbarer Plotter, Bild im QLabel (Tests, offscreen)."""

    def __init__(self, parent=None):
        import pyvista as pv
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(200, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.plotter = pv.Plotter(off_screen=True, window_size=[900, 600])
        self.plotter.set_background("white")
        self.plotter.add_axes(xlabel="x", ylabel="y", zlabel="z")

    @property
    def widget(self):
        return self

    def refresh(self) -> None:
        img = np.ascontiguousarray(self.plotter.screenshot(return_img=True))
        h, w, _ = img.shape
        q = QImage(img.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self.setPixmap(QPixmap.fromImage(q))

    def close_plotter(self) -> None:
        self.plotter.close()


class _InteractiveCanvas:
    def __init__(self, parent=None):
        from pyvistaqt import QtInteractor
        self.plotter = QtInteractor(parent)
        self.plotter.set_background("white")
        self.plotter.enable_depth_peeling()
        self.plotter.add_axes(xlabel="x", ylabel="y", zlabel="z")

    @property
    def widget(self):
        return self.plotter

    def refresh(self) -> None:
        self.plotter.render()

    def close_plotter(self) -> None:
        self.plotter.close()


# ---------------------------------------------------------------------------
# Analysefenster
# ---------------------------------------------------------------------------
class Layout3DDock(QDockWidget):
    """Drehbare 3D-Ansicht mit Einstellungen wie Zemax."""

    title = QT_TRANSLATE_NOOP("", "3D-Ansicht")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.title = tr(type(self).title)
        self.setWindowTitle(self.title)
        self.setObjectName("Layout3DDock")
        self.result = None
        self.scene = None
        self.canvas = None
        self._dirty = False
        self._first = True
        self._n_surf = 0

        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        self.btn_settings = QPushButton(tr("Einstellungen"))
        self.btn_settings.setCheckable(True)
        self.btn_settings.setChecked(True)
        bar.addWidget(self.btn_settings)
        self.view_buttons = {}
        for key, text, tip in (
                ("x", tr("Ansicht x"), tr("Blick entlang x "
                                                    "(Schnitt y-z)")),
                ("y", tr("Ansicht y"), tr("Blick entlang y "
                                                    "(Schnitt x-z)")),
                ("z", tr("Ansicht z"), tr("Blick entlang z")),
                ("iso", tr("Isometrisch"), tr("Schräg von "
                                                        "vorn oben"))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            bar.addWidget(b)
            self.view_buttons[key] = b
        bar.addStretch(1)
        self.btn_png = QPushButton(tr("Als PNG speichern …"))
        self.btn_png.clicked.connect(self.export_png)
        bar.addWidget(self.btn_png)
        outer.addLayout(bar)

        self.split = QSplitter(Qt.Horizontal)
        self.panel = self._build_panel()
        scroll = QScrollArea()
        scroll.setWidget(self.panel)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(210)
        self.scroll = scroll
        self.split.addWidget(scroll)
        self.holder = QWidget()
        self.holder_layout = QVBoxLayout(self.holder)
        self.holder_layout.setContentsMargins(0, 0, 0, 0)
        self.split.addWidget(self.holder)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([230, 800])
        outer.addWidget(self.split, 1)
        self.info = QLabel("")
        self.info.setStyleSheet("color: gray;")
        outer.addWidget(self.info)
        self.btn_settings.toggled.connect(self.scroll.setVisible)
        self.setWidget(root)
        if not available():
            self.info.setText(unavailable_hint())
            for w in (self.btn_png, *self.view_buttons.values()):
                w.setEnabled(False)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(0)
        self.timer.timeout.connect(self.redraw)
        self.visibilityChanged.connect(self._on_visible)

    # --- Einstellungen ------------------------------------------------------
    def _build_panel(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(4, 4, 4, 4)
        self.sp_first = QSpinBox()
        self.sp_last = QSpinBox()
        self.sp_last.setSpecialValueText(tr("Bild"))
        self.sp_last.setMinimum(-1)
        self.sp_first.setValue(1)
        self.sp_last.setValue(-1)
        self.cb_field = QComboBox()
        self.cb_wave = QComboBox()
        self.sp_rays = QSpinBox()
        self.sp_rays.setRange(1, 99)
        self.sp_rays.setValue(7)
        self.cb_pattern = QComboBox()
        for key, text in (("y", tr("y-Fächer")),
                          ("x", tr("x-Fächer")),
                          ("xy", tr("xy-Fächer")),
                          ("ring", tr("Ring")),
                          ("grid", tr("Raster"))):
            self.cb_pattern.addItem(text, key)
        self.cb_color = QComboBox()
        self.cb_color.addItem(tr("Feld"), "field")
        self.cb_color.addItem(tr("Wellenlänge"), "wave")
        self.cb_mode = QComboBox()
        self.cb_mode.addItem(tr("schattiert"), "shaded")
        self.cb_mode.addItem(tr("Drahtmodell"), "wire")
        self.cb_section = QComboBox()
        for key, text in (("full", tr("ganz")), ("3/4", "3/4"),
                          ("1/2", "1/2")):
            self.cb_section.addItem(text, key)
        self.chk_edges = QCheckBox(tr("Flächenränder"))
        self.chk_edges.setChecked(True)
        self.chk_vig = QCheckBox(tr("Vignettierte ausblenden"))
        self.chk_par = QCheckBox(tr("Parallelprojektion"))
        f.addRow(tr("Erste Fläche"), self.sp_first)
        f.addRow(tr("Letzte Fläche"), self.sp_last)
        f.addRow(tr("Feld"), self.cb_field)
        f.addRow(tr("Wellenlänge"), self.cb_wave)
        f.addRow(tr("Strahlen"), self.sp_rays)
        f.addRow(tr("Muster"), self.cb_pattern)
        f.addRow(tr("Farbe nach"), self.cb_color)
        f.addRow(tr("Darstellung"), self.cb_mode)
        f.addRow(tr("Schnitt"), self.cb_section)
        f.addRow(self.chk_edges)
        f.addRow(self.chk_vig)
        f.addRow(self.chk_par)
        self.sp_rays.setToolTip(tr(
            "Strahlen je Feld und Wellenlänge; beim Raster je Richtung"))
        self.cb_section.setToolTip(tr(
            "Linsen aufgeschnitten zeichnen (Blick ins Innere)"))
        for sp in (self.sp_first, self.sp_last, self.sp_rays):
            sp.valueChanged.connect(self._settings_changed)
        for cb in (self.cb_field, self.cb_wave, self.cb_pattern,
                   self.cb_color, self.cb_mode, self.cb_section):
            cb.currentIndexChanged.connect(self._settings_changed)
        for ch in (self.chk_edges, self.chk_vig, self.chk_par):
            ch.toggled.connect(self._settings_changed)
        return w

    def settings(self) -> scene3d.Scene3DSettings:
        return scene3d.Scene3DSettings(
            first=self.sp_first.value(), last=self.sp_last.value(),
            field=self.cb_field.currentData(),
            wave=self.cb_wave.currentData(), n_rays=self.sp_rays.value(),
            pattern=self.cb_pattern.currentData(),
            delete_vignetted=self.chk_vig.isChecked(),
            section=self.cb_section.currentData())

    def options(self) -> ViewOptions:
        return ViewOptions(self.cb_mode.currentData(),
                           self.chk_edges.isChecked(),
                           self.cb_color.currentData(),
                           self.chk_par.isChecked())

    def _settings_changed(self, *_):
        if self.result is not None and self.isVisible():
            self.timer.start()

    def _sync_controls(self, result) -> None:
        """Flächen-, Feld- und Wellenlängenauswahl an das System anpassen,
        Auswahl möglichst behalten."""
        model = result.model
        n = len(model.system)
        widgets = (self.sp_first, self.sp_last, self.cb_field, self.cb_wave)
        for w in widgets:
            w.blockSignals(True)
        try:
            if n != self._n_surf:
                self.sp_first.setRange(0, n - 1)
                self.sp_last.setRange(-1, n - 1)
                self._n_surf = n
            f_old = self.cb_field.currentData()
            w_old = self.cb_wave.currentData()
            self.cb_field.clear()
            self.cb_field.addItem(tr("alle"), None)
            for k, (fv, _w) in enumerate(model.doc_system.fields):
                self.cb_field.addItem(f"{k + 1}: "
                                      f"{_field_label(model, fv)}", k)
            self.cb_wave.clear()
            self.cb_wave.addItem(tr("alle"), None)
            for k, wl in enumerate(model.wavelengths):
                self.cb_wave.addItem(f"{k + 1}: {dt.fixed(wl, 4, 'µm')}", k)
            for cb, old in ((self.cb_field, f_old), (self.cb_wave, w_old)):
                i = cb.findData(old)
                cb.setCurrentIndex(i if i >= 0 else 0)
        finally:
            for w in widgets:
                w.blockSignals(False)

    # --- Ablauf wie die anderen Analysefenster ------------------------------
    def set_busy(self, busy: bool) -> None:
        if busy:
            self.info.setText(tr("rechnet …"))

    def show_result(self, result) -> None:
        self.result = result
        if result is not None and result.model is not None and \
                result.model.ok:
            self._sync_controls(result)
        if self.isVisible():
            self.redraw()
        else:
            self._dirty = True

    def _on_visible(self, visible: bool) -> None:
        if visible and (self._dirty or self.canvas is None):
            self.redraw()

    def _ensure_canvas(self) -> bool:
        if self.canvas is not None:
            return True
        if not available():
            return False
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self.canvas = _ImageCanvas(self.holder)
        else:
            self.canvas = _InteractiveCanvas(self.holder)
        self.holder_layout.addWidget(self.canvas.widget)
        return True

    def redraw(self) -> None:
        self._dirty = False
        r = self.result
        if not self._ensure_canvas():
            self.info.setText(unavailable_hint())
            return
        if r is None or r.model is None or not r.model.ok or \
                r.layout is None:
            self.info.setText(tr("Kein Rechenmodell."))
            return
        try:
            self.scene = scene3d.build_scene(r, self.settings())
        except Exception as e:  # noqa: BLE001 - Klartext im Fenster
            self.info.setText(tr("3D-Ansicht: {e}").format(e=e))
            return
        pl = self.canvas.plotter
        cam = None if self._first else pl.camera_position
        pl.clear_actors()
        if hasattr(pl, "remove_legend"):
            pl.remove_legend()
        populate(pl, self.scene, self.options(), r.model)
        if cam is None:
            set_view(pl, "iso")
            self._first = False
        else:
            pl.camera_position = cam
        self.canvas.refresh()
        n_rays = sum(len(b.paths) for b in self.scene.rays)
        text = tr("{n} Strahlen. Linke Maustaste dreht, Mausrad zoomt, "
                       "Umschalt + linke Maustaste verschiebt.").format(
                           n=n_rays)
        if self.scene.issues:
            text = self.scene.issues[0] + "  " + text
        self.info.setText(text)

    def set_view(self, name: str) -> None:
        if self.canvas is None or self.scene is None:
            return
        set_view(self.canvas.plotter, name)
        self.canvas.refresh()

    def export_png(self, path: str | None = None) -> str | None:
        if self.canvas is None or self.scene is None:
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, tr("3D-Ansicht als PNG speichern"),
                tr("3d_ansicht.png"), tr("PNG-Bild (*.png)"))
            if not path:
                return None
        self.canvas.plotter.screenshot(path)
        return path

    def shutdown(self) -> None:
        """Plotter freigeben (beim Schließen des Hauptfensters)."""
        if self.canvas is not None:
            self.canvas.close_plotter()
            self.canvas = None


# ---------------------------------------------------------------------------
# HTML-Export mit Plotly (drehbar im Browser, Moodle)
# ---------------------------------------------------------------------------
def figure(result):
    """Plotly-Figur aus einem :class:`AnalysisResult` (oder None)."""
    import plotly.graph_objects as go
    lay = result.layout
    if lay is None:
        return None
    traces = []
    for s in lay.surfaces:
        if s.coordbrk or s.mesh is None:
            continue
        m = s.mesh
        nr, nphi, _ = m.shape
        pts = m.reshape(-1, 3)
        ii, jj, kk = [], [], []
        for a in range(nr - 1):
            for b in range(nphi - 1):
                p0 = a * nphi + b
                p1, p2, p3 = p0 + 1, p0 + nphi, p0 + nphi + 1
                ii += [p0, p1]
                jj += [p2, p2]
                kk += [p1, p3]
        color = ("#a0a0a8" if s.mirror else
                 "#6fa0d8" if s.glass_after else "#c8c8c8")
        opac = 0.85 if s.mirror else 0.35
        traces.append(go.Mesh3d(
            x=pts[:, 2], y=pts[:, 0], z=pts[:, 1], i=ii, j=jj, k=kk,
            color=color, opacity=opac, name=s.label, hovertext=s.label,
            hoverinfo="text", showlegend=False, flatshading=True))
        rim = m[-1]
        traces.append(go.Scatter3d(
            x=rim[:, 2], y=rim[:, 0], z=rim[:, 1], mode="lines",
            line=dict(color="black", width=2), showlegend=False,
            hoverinfo="skip"))
    for k, rp in enumerate(lay.rays):
        c = FIELD_COLORS[rp.field_index % len(FIELD_COLORS)]
        x = rp.x if rp.x is not None else np.zeros_like(rp.y)
        xs, ys, zs = [], [], []
        for j in range(rp.z.shape[1]):
            xs += list(rp.z[:, j]) + [None]
            ys += list(x[:, j]) + [None]
            zs += list(rp.y[:, j]) + [None]
        traces.append(go.Scatter3d(
            x=xs, y=ys, z=zs, mode="lines", line=dict(color=c, width=2),
            name=_field_label(result.model, lay.fields[k]),
            hoverinfo="skip"))
    fig = go.Figure(traces)
    fig.update_layout(
        title=result.model.system.name, margin=dict(l=0, r=0, t=30, b=0),
        scene=dict(aspectmode="data", xaxis_title="z / mm",
                   yaxis_title="x / mm", zaxis_title="y / mm",
                   camera=dict(eye=dict(x=0.2, y=-2.0, z=0.6),
                               up=dict(x=0, y=0, z=1))),
        legend=dict(title=tr("Feld")))
    return fig


__all__ = ["Layout3DDock", "ViewOptions", "available", "figure",
           "populate", "render_png", "scene_items", "set_view"]
