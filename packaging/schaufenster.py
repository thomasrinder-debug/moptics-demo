"""Bilder für das Schaufenster der Demo (README, Social Preview).

Aufruf im exportierten Demo-Repo (Paket ``moptics`` im Pfad)::

    python packaging/schaufenster.py ZIELORDNER [--lang en|de]
        [--prisma examples/out/prisma_bk7.mdesign] [--nur kandidaten,...]

Nimmt nur Beispiele der Demo auf. Die Fenster erscheinen kurz auf dem
Bildschirm (die 3D-Ansicht braucht eine echte Grafikausgabe). Die
Einstellungen des Benutzers bleiben unberührt: ``MOPTICS_SETTINGS`` zeigt
auf eine Wegwerfdatei.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import tempfile
import time

import numpy as np

os.environ["MOPTICS_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="moptics_schaufenster_"), "einstellungen.ini")

# Dispersion sichtbar machen: sieben Wellenlängen von Blau bis Rot
WL_RGB = [(0.45 + 0.035 * k, 1.0) for k in range(7)]
# Systeme, deren Strahlen nach Wellenlänge gefärbt werden
NACH_WELLE = {"prisma", "gitter_o7", "littrow"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ziel")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--prisma", default="examples/out/prisma_bk7.mdesign")
    ap.add_argument("--nur", default="")
    a = ap.parse_args()
    ziel = os.path.abspath(a.ziel)
    os.makedirs(ziel, exist_ok=True)
    nur = set(filter(None, a.nur.split(",")))

    def soll(name):
        return not nur or name in nur

    from moptics.gui import i18n
    i18n.save_language(a.lang)
    from PySide6.QtCore import QCoreApplication, Qt
    from moptics.design import examples, fileio
    from moptics.design.document import Cell, SurfaceRow
    from moptics.design.examples_k9a import (littrow_grating,
                                             transmission_grating)
    from moptics.gui.app import application, wait_for_result
    from moptics.gui.main_window import MainWindow

    app = application()
    app.setQuitOnLastWindowClosed(False)
    W, H = 1600, 960

    def settle(sec=0.4):
        t0 = time.monotonic()
        while time.monotonic() - t0 < sec:
            QCoreApplication.processEvents()
            time.sleep(0.01)

    def save(widget, name):
        settle()
        p = os.path.join(ziel, name + ".png")
        widget.grab().save(p)
        print(p)
        return p

    def window(doc, mode="expert"):
        win = MainWindow(doc)
        win.ask = lambda: True
        win.set_mode(mode, save=False)
        win.resize(W, H)
        win.move(20, 20)
        win.show()
        wait_for_result(win, 120)
        settle()
        return win

    def arrange(win, bottom=470, right=560):
        win.resizeDocks([win.layout_dock, win.spot_dock],
                        [W // 2, W // 2], Qt.Horizontal)
        win.resizeDocks([win.layout_dock], [bottom], Qt.Vertical)
        win.resizeDocks([win.char_dock], [right], Qt.Horizontal)
        settle()

    def prisma():
        doc = fileio.load(a.prisma)
        # Schirm senkrecht zum austretenden Strahl: Koordinatenbruch hinter
        # Fläche 2 um den Austrittswinkel (im Minimum gleich eps1)
        ids = [r.id for r in doc.rows]
        eps1 = doc.rows[ids.index("s2")].tilt_x.value
        i = ids.index("s5")
        abstand = doc.rows[i].thickness
        doc.rows[i].thickness = Cell(0.0)
        doc.rows.insert(i + 1, SurfaceRow(
            "s7", kind="COORDBRK", comment="Strahlrichtung",
            tilt_x=Cell(eps1),
            thickness=abstand))
        doc.system.wavelengths = list(WL_RGB)
        doc.system.primary = 3
        return doc

    def view3d(win, view="iso", zoom=1.3, size=(1300, 760), welle=False,
               letzte=None):
        d = win.layout3d_dock
        d.setFloating(True)
        d.resize(*size)
        d.show()
        d.raise_()
        settle(0.5)
        if welle:
            d.cb_color.setCurrentIndex(d.cb_color.findData("wave"))
        if letzte is not None:
            d.sp_last.setValue(letzte)
        settle(0.3)
        d.redraw()
        settle(0.5)
        d.set_view(view)
        d.canvas.plotter.camera.zoom(zoom)
        d.canvas.refresh()
        settle(0.5)
        return d

    systeme = {
        "newton": examples.newton,
        "faltspiegel": examples.fold_mirror,
        "oap": examples.off_axis_parabola,
        "achromat": examples.achromat,
        "littrow": littrow_grating,
        "gitter_o7": transmission_grating,
        "prisma": prisma,
    }

    # 1 Kandidaten für den Aufmacher: 3D-Bild je System
    for name, make in systeme.items():
        if soll("kandidaten") or soll("k_" + name):
            win = window(make())
            d = view3d(win, welle=name in NACH_WELLE,
                       letzte=None)
            print(d.export_png(os.path.join(ziel, f"k3d_{name}.png")))
            d.setFloating(False)
            win.close()

    # 2 Aufmacher: Drehung in der 3D-Ansicht (Einzelbilder)
    for name in ("newton", "prisma", "gitter_o7", "faltspiegel"):
        if not soll("gif_" + name):
            continue
        win = window(systeme[name]())
        d = view3d(win, zoom=1.25, size=(1000, 620),
                   welle=name in NACH_WELLE,
                   letzte=None)
        cam = d.canvas.plotter.camera
        ordner = os.path.join(ziel, "gif_" + name)
        os.makedirs(ordner, exist_ok=True)
        # Pendel um die senkrechte Achse (y) durch den Brennpunkt der
        # Kamera, Höhenwinkel bleibt; so kippt das Bild nie über Kopf
        fp = np.array(cam.focal_point)
        v = np.array(cam.position) - fp
        r = float(np.linalg.norm(v))
        hoehe = math.asin(v[1] / r)
        phi0 = math.atan2(v[0], v[2])
        n = 72
        for i in range(n):
            phi = phi0 + math.radians(40.0) * math.sin(2 * math.pi * i / n)
            cam.position = tuple(fp + r * np.array([
                math.cos(hoehe) * math.sin(phi), math.sin(hoehe),
                math.cos(hoehe) * math.cos(phi)]))
            cam.up = (0.0, 1.0, 0.0)
            d.canvas.refresh()
            settle(0.05)
            d.export_png(os.path.join(ordner, f"f{i:03d}.png"))
        print(ordner)
        d.setFloating(False)
        win.close()

    # 3 Fenster der Lehrbeispiele
    for name in ("prisma", "gitter_o7", "littrow"):
        if not soll("fenster_" + name):
            continue
        win = window(systeme[name]())
        arrange(win)
        save(win, "fenster_" + name)
        win.close()

    # 4 Hauptfenster in der Sprache (Menü für den Sprachvergleich)
    if soll("hauptfenster"):
        win = window(examples.achromat())
        arrange(win)
        save(win, "hauptfenster")
        win.close()
    settle()


if __name__ == "__main__":
    sys.exit(main())
