"""Programmstart und Bildschirmfotos."""

from __future__ import annotations

import argparse
import os
import sys
import time

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from ..design import fileio
from ..design.examples import EXAMPLES
from . import i18n
from .main_window import MainWindow


def application() -> QApplication:
    if (os.environ.get("QT_QPA_PLATFORM") == "offscreen"
            and "QT_QPA_FONTDIR" not in os.environ and os.name == "nt"):
        # offscreen findet unter Windows sonst keine Schriften
        os.environ["QT_QPA_FONTDIR"] = os.path.join(
            os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
        app.setApplicationName("moptics Designer")
        app.setOrganizationName("HAW Kiel")
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and os.name == "nt":
            app.setFont(QFont("Segoe UI", 9))   # sonst erste Schrift im Ordner
        i18n.install(i18n.saved_language())
    return app


def _private_settings() -> None:
    """Bildschirmfotos lesen und schreiben keine Benutzereinstellungen
    (Sprache, Modus, Fensteranordnung): Umlenkung in eine Wegwerf-INI."""
    if not os.environ.get("MOPTICS_SETTINGS"):
        import tempfile
        os.environ["MOPTICS_SETTINGS"] = os.path.join(
            tempfile.mkdtemp(prefix="moptics_bilder_"), "settings.ini")


def wait_for_result(win: MainWindow, timeout: float = 60.0) -> bool:
    """Ereignisse verarbeiten, bis das Ergebnis der aktuellen Revision da
    ist (für Tests und Bildschirmfotos)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        QCoreApplication.processEvents()
        r = win.result
        if r is not None and r.revision == win.doc.revision and \
                not win.calc.busy and not win.timer.isActive():
            return True
        time.sleep(0.005)
    return False


SLUGS = {"Achromat": "achromat", "Bertele-Objektiv": "bertele",
         "Newton-Teleskop": "newton", "Faltspiegel 90°": "faltspiegel",
         "Off-axis-Parabolspiegel": "oap"}


def _slug(name: str) -> str:
    if name in SLUGS:
        return SLUGS[name]
    return "".join(c for c in name.split("-")[0].lower()
                   if c.isascii() and c.isalnum()) or "beispiel"


def screenshots(outdir: str, examples=("Achromat", "Bertele-Objektiv"),
                size=(1600, 1000), engine: str | None = None,
                layout_only=()) -> list[str]:
    """Hauptfenster und die Analysefenster der Beispiele als PNG.

    ``engine``: Rechenweg erzwingen ("numpy"/"kern"), sonst Vorgabe.
    Beispiele in ``layout_only`` bekommen nur Hauptfenster, 2D-Layout
    (beide Schnitte), Spot und Bericht."""
    import dataclasses
    _private_settings()
    app = application()
    os.makedirs(outdir, exist_ok=True)
    paths = []
    for name in examples:
        win = MainWindow(EXAMPLES[name]())
        win.ask = lambda: True
        if engine is not None:
            win.calc.settings = dataclasses.replace(win.calc.settings,
                                                    engine=engine)
            wait_for_result(win)
            win.recompute()
        win.resize(*size)
        win.show()
        wait_for_result(win)
        for d in (win.spot_dock, win.fan_dock):
            d.show()
        base = _slug(name)
        win.spot_dock.raise_()
        app.processEvents()
        for d in win.docks:
            if hasattr(d, "redraw"):
                d.redraw()
        app.processEvents()
        p = os.path.join(outdir, f"{base}_hauptfenster.png")
        win.grab().save(p)
        paths.append(p)
        shots = ((win.layout_dock, "layout"),
                 (win.spot_dock, "spot"), (win.fan_dock, "rayfan"),
                 (win.char_dock, "kenngroessen"),
                 (win.aberr_dock, "bildfehler"),
                 (win.ray_dock, "strahl"),
                 (win.report_dock, "bericht"))
        if name in layout_only:
            shots = ((win.layout_dock, "layout"),
                     (win.layout_dock, "layout_xz"),
                     (win.spot_dock, "spot"), (win.report_dock, "bericht"))
        for dock, tag in shots:
            if tag.startswith("layout") and hasattr(dock, "plane"):
                dock.plane.setCurrentIndex(1 if tag == "layout_xz" else 0)
            dock.setFloating(True)
            dock.resize(1100, 750)
            dock.show()
            dock.raise_()
            app.processEvents()
            if hasattr(dock, "redraw"):
                dock.redraw()
            elif hasattr(dock, "recompute"):
                dock.recompute()
            app.processEvents()
            p = os.path.join(outdir, f"{base}_{tag}.png")
            dock.grab().save(p)
            paths.append(p)
            dock.setFloating(False)
        if name == examples[0] and name not in layout_only:
            win.open_glass_map()
            win.glass_dialog.resize(1100, 600)
            app.processEvents()
            win.glass_dialog.draw()
            app.processEvents()
            p = os.path.join(outdir, "glaskarte.png")
            win.glass_dialog.grab().save(p)
            paths.append(p)
            win.glass_dialog.close()
        win.close()
    return paths


def screenshots_language(outdir: str, size=(1500, 950)) -> list[str]:
    """Bildschirmfotos zu GUI_KONZEPT B.15 in beiden Sprachen: Hauptfenster
    (Achromat) und die Seiten des Assistenten (Kepler-Fernrohr)."""
    from .assistant import AssistantWizard
    _private_settings()
    app = application()
    os.makedirs(outdir, exist_ok=True)
    paths = []
    old = i18n.language()
    try:
        for lang in i18n.LANGUAGES:
            i18n.install(lang)
            win = MainWindow(EXAMPLES["Achromat"]())
            win.ask = lambda: True
            win.set_mode("assistant", save=False)
            win.resize(*size)
            win.show()
            wait_for_result(win)
            for d in win.docks:
                if hasattr(d, "redraw"):
                    d.redraw()
            app.processEvents()
            p = os.path.join(outdir, f"sprache_{lang}_hauptfenster.png")
            win.grab().save(p)
            paths.append(p)
            dlg = AssistantWizard(win, "kepler")
            dlg.resize(900, 640)
            dlg.show()
            for k, tag in enumerate(("aufgabe", "eckdaten", "licht",
                                     "zusammenfassung")):
                if k:
                    dlg.next()
                app.processEvents()
                p = os.path.join(outdir, f"assistent_{lang}_{k + 1}_{tag}.png")
                dlg.grab().save(p)
                paths.append(p)
            dlg.reject()
            win.close()
    finally:
        i18n.install(old)
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m moptics.gui",
                                 description="moptics Designer")
    ap.add_argument("datei", nargs="?", help=".mdesign-Datei")
    ap.add_argument("--beispiel", choices=list(EXAMPLES),
                    help="Beispielsystem laden")
    ap.add_argument("--bilder", metavar="ORDNER",
                    help="Bildschirmfotos der Beispiele speichern und enden")
    ap.add_argument("--sprache", choices=list(i18n.LANGUAGES),
                    help="Sprache der Oberfläche (sonst die zuletzt gewählte)")
    ap.add_argument("--bilder-sprache", metavar="ORDNER",
                    help="Bildschirmfotos Deutsch und Englisch mit Assistent "
                         "speichern und enden")
    args = ap.parse_args(argv)
    if args.sprache:
        os.environ["MOPTICS_LANG"] = args.sprache
    if args.bilder_sprache:
        for p in screenshots_language(args.bilder_sprache):
            print(p)
        return 0
    if args.bilder:
        for p in screenshots(args.bilder):
            print(p)
        return 0
    app = application()
    doc = None
    if args.datei:
        doc = fileio.load(args.datei)
    elif args.beispiel:
        doc = EXAMPLES[args.beispiel]()
    win = MainWindow(doc)
    if args.datei:
        win.path = os.path.abspath(args.datei)
        win._update_title()
    win.show()
    return app.exec()
