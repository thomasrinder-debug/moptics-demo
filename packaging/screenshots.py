"""Bildschirmfotos der Funktionen für README und Release-Seite aufnehmen.

Aufruf (Paket ``moptics`` im Pfad, z. B. das exportierte Demo-Repo)::

    python packaging/screenshots.py ZIELORDNER [--lang de|en]

Die Fenster erscheinen kurz auf dem Bildschirm (die 3D-Ansicht braucht eine
echte Grafikausgabe). Die Einstellungen des Benutzers bleiben unberührt:
``MOPTICS_SETTINGS`` zeigt auf eine Wegwerfdatei.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time

os.environ["MOPTICS_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="moptics_fotos_"), "einstellungen.ini")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ziel")
    ap.add_argument("--lang", default="de")
    a = ap.parse_args()
    ziel = os.path.abspath(a.ziel)
    os.makedirs(ziel, exist_ok=True)

    from moptics.gui import i18n
    i18n.save_language(a.lang)
    from PySide6.QtCore import QCoreApplication, Qt
    from moptics.design import examples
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

    # 1 Hauptfenster: Achromat
    win = window(examples.achromat())
    arrange(win)
    save(win, "01_hauptfenster")

    # 2 Spotdiagramm, Ray Fan, Bildfehler groß
    for dock, name in ((win.spot_dock, "02_spot"),
                       (win.fan_dock, "03_rayfan"),
                       (win.aberr_dock, "04_bildfehler")):
        dock.setFloating(True)
        dock.resize(1300, 620)
        dock.show()
        dock.raise_()
        settle(0.3)
        if hasattr(dock, "redraw"):
            dock.redraw()
        save(dock, name)
        dock.setFloating(False)

    # 3 Glaskarte
    win.open_glass_map()
    win.glass_dialog.resize(1100, 720)
    win.glass_dialog.draw()
    save(win.glass_dialog, "05_glaskarte")
    win.glass_dialog.close()

    win.close()

    from moptics.design.document import optimization_available
    demo = not optimization_available()

    # 4 Optimierung: Radien als Variablen, ein lokaler Lauf (nicht in der Demo)
    doc = examples.achromat()
    for r in ("s1", "s2", "s3"):
        doc.toggle_variable(r, "radius")
    win = window(doc)
    arrange(win)
    win.open_optimize()
    dlg = win.optimize_dialog
    if demo:
        dlg = None
    if dlg is not None:
        dlg.resize(820, 760)
        dlg.start(False)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 30 and dlg._thread is not None:
            settle(0.2)
        settle(3.0)
        save(dlg, "06_optimierung")
        dlg.close()
    win.close()

    # 5 3D-Ansichten
    for make, name, view, zoom in (
            (examples.newton, "07_3d_newton", "iso", 1.4),
            (examples.fold_mirror, "08_3d_faltspiegel", "iso", 1.3),
            # Demo: Bertele (14 Flächen) rechnet nicht, dafür der Achromat
            ((examples.achromat, "09_3d_achromat", "iso", 1.6) if demo else
             (examples.bertele, "09_3d_bertele", "iso", 1.2)),
            (examples.off_axis_parabola, "10_3d_oap", "iso", 1.3)):
        win = window(make())
        d = win.layout3d_dock
        d.setFloating(True)
        d.resize(1300, 760)
        d.show()
        d.raise_()
        settle(0.5)
        d.redraw()
        settle(0.5)
        d.set_view(view)
        d.canvas.plotter.camera.zoom(zoom)
        d.canvas.refresh()
        settle(0.5)
        save(d, name)
        p = d.export_png(os.path.join(ziel, name + "_bild.png"))
        print(p)
        d.setFloating(False)
        win.layout_dock.raise_()
        win.spot_dock.raise_()
        arrange(win)
        save(win, name.replace("_3d_", "_fenster_"))
        win.close()

    # 6 Assistent
    from moptics.gui.assistant import AssistantWizard
    win = window(examples.achromat(), mode="assistant")
    dlg = AssistantWizard(win)
    dlg.show()
    save(dlg, "11_assistent_aufgabe")
    dlg.set_task("achromat")
    dlg.next()
    save(dlg, "12_assistent_eingaben")
    dlg.next()
    dlg.next()
    settle(1.0)
    save(dlg, "13_assistent_ergebnis")
    dlg.close()
    save(win, "14_modus_assistent")
    win.close()

    # 7 Parameterkurve (Universal-Diagramm)
    win = window(examples.achromat())
    u = win.universal_dock
    u.setFloating(True)
    u.resize(1300, 680)
    u.show()
    u.raise_()
    u.set_parameter("cell", "radius", row_id="s1", start=120.0,
                    stop=600.0, steps=41)
    u.set_operand("REAY", -1, hy=1.0, py=1.0)
    settle(1.0)
    wait_for_result(win, 60)
    u.draw(win.result)
    settle(1.5)
    save(u, "15_parameterkurve")
    win.close()

    # 8 Großes System (Bertele, 14 Flächen): in der Demo nur Tabelle
    win = window(examples.bertele())
    arrange(win)
    if win.demo_box is not None:
        win.demo_box.close()
    save(win, "16_nur_lesen")
    win.close()
    settle()


if __name__ == "__main__":
    sys.exit(main())
