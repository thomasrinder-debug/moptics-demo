"""Rauchtest des installierten moptics Designers.

Läuft im fertigen Paket::

    moptics-designer.exe --rauchtest BERICHT.json [--offscreen] [--bilder ORDNER]

und prüft: läuft ohne fremdes Python (Module und DLLs nur aus dem
Programmordner oder Windows), Rust-Kern geladen und passend zur
Python-Seite, genau die fünf Glaskataloge, alle Beispiele aus
``moptics.design.examples`` rechnen (Spot) und zeichnen (Spot-Fenster,
3D-Ansicht mit VTK), Glaskarte, Speichern und Laden einer
``.mdesign``-Datei, Englisch; mit ``--profil demo`` dazu die Grenze der
Demo (höchstens 6 Flächen, größere Systeme nur lesen). Ohne ``--offscreen`` öffnet er echte
Fenster (interaktive 3D-Ansicht mit OpenGL), wie bei den Nutzern.

Ergebnis: JSON-Bericht, Exitcode 0 wenn alles bestanden. Die Einstellungen
des Programms schreibt der Test in eine Ini-Datei im Temp-Ordner, nicht in
die Registry des Nutzers.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
import tempfile
import time
import traceback

EXPECTED_CATALOGS = {"CDGM", "EYE", "HOYA", "OHARA", "SCHOTT"}


class Report:
    def __init__(self):
        self.checks: list[dict] = []
        self.t0 = time.perf_counter()

    def check(self, name: str, ok: bool, detail="") -> bool:
        self.checks.append({"name": name, "ok": bool(ok),
                            "detail": str(detail)[:2000],
                            "t": round(time.perf_counter() - self.t0, 2)})
        print(("OK    " if ok else "FEHLER") + f"  {name}  {detail}"[:300],
              flush=True)
        return bool(ok)

    def run(self, name: str, fn):
        try:
            res = fn()
        except Exception:  # noqa: BLE001 - Bericht statt Abbruch
            return self.check(name, False, traceback.format_exc())
        if isinstance(res, tuple):
            return self.check(name, res[0], res[1])
        return self.check(name, bool(res), "" if res is True else res)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c["ok"] for c in self.checks)


def _loaded_dlls() -> list[str]:
    """Pfade aller im Prozess geladenen Module (Windows, psapi)."""
    import ctypes
    from ctypes import wintypes
    psapi = ctypes.WinDLL("psapi")
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    proc = k32.GetCurrentProcess()
    arr = (wintypes.HMODULE * 4096)()
    need = wintypes.DWORD()
    psapi.EnumProcessModules.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    psapi.EnumProcessModules(proc, arr, ctypes.sizeof(arr),
                             ctypes.byref(need))
    n = need.value // ctypes.sizeof(wintypes.HMODULE)
    out = []
    buf = ctypes.create_unicode_buffer(1024)
    k32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR,
                                       wintypes.DWORD]
    for h in arr[:n]:
        k32.GetModuleFileNameW(h, buf, 1024)
        out.append(buf.value)
    return out


def check_isolation(rep: Report) -> None:
    frozen = getattr(sys, "frozen", False)
    rep.check("Paket (PyInstaller)", frozen, sys.executable)
    if not frozen:
        return
    base = os.path.normcase(os.path.dirname(sys.executable))
    windir = os.path.normcase(os.environ.get("WINDIR", r"C:\Windows"))

    def mods():
        bad = []
        for name, m in list(sys.modules.items()):
            f = getattr(m, "__file__", None)
            # Bootstrap-Module von PyInstaller tragen relative Namen
            if (f and os.path.isabs(f)
                    and not os.path.normcase(f).startswith(base)):
                bad.append(f"{name}: {f}")
        return (not bad, "; ".join(bad[:10]) or
                f"{len(sys.modules)} Module aus dem Programmordner")
    rep.run("Python-Module nur aus dem Programmordner", mods)

    def dlls():
        # Fremd sind DLLs außerhalb von Programmordner und Windows. Virenscanner
        # und Grafiktreiber laden sich selbst ein (nur Hinweis); ein Fehler ist
        # es, wenn Python-, Qt- oder VTK-Teile von woanders kommen.
        paths = _loaded_dlls()
        foreign = [p for p in paths
                   if not os.path.normcase(p).startswith((base, windir))]
        key = ("python", "site-packages", ".venv", "qt6", "pyside",
               "shiboken", "vtk", "numpy", "scipy", "_kern")
        bad = [p for p in foreign
               if any(k in os.path.basename(p).lower() or
                      k in os.path.dirname(p).lower() for k in key)]
        return (not bad, "; ".join(bad[:15]) or
                f"{len(paths)} DLLs; außerhalb von Programmordner und "
                f"Windows nur: {'; '.join(foreign) or 'keine'}")
    rep.run("DLLs nur aus Programmordner und Windows", dlls)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="moptics-designer --rauchtest")
    ap.add_argument("bericht", help="JSON-Bericht")
    ap.add_argument("--offscreen", action="store_true",
                    help="ohne Bildschirm (3D als Bild statt OpenGL-Fenster)")
    ap.add_argument("--bilder", help="Bildschirmfotos hierhin")
    ap.add_argument("--kataloge", default=",".join(sorted(EXPECTED_CATALOGS)),
                    help="erwartete Glaskataloge, durch Komma getrennt")
    ap.add_argument("--profil", help="erwartetes Profil (alpha, demo)")
    args = ap.parse_args(argv)
    if args.offscreen:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["MOPTICS_LANG"] = "de"
    shots = args.bilder or tempfile.mkdtemp(prefix="moptics_rauchtest_")
    os.makedirs(shots, exist_ok=True)

    rep = Report()
    rep.check("System", True, f"{platform.platform()}, Python "
              f"{platform.python_version()}, Nutzer "
              f"{os.environ.get('USERNAME', '?')}")
    try:
        _run(rep, shots, set(args.kataloge.split(",")), args.profil)
    except Exception:  # noqa: BLE001
        rep.check("Rauchtest abgebrochen", False, traceback.format_exc())
    check_isolation(rep)   # zum Schluss: alle Module und DLLs sind geladen

    data = {"ok": rep.ok, "exe": sys.executable, "bilder": shots,
            "sekunden": round(time.perf_counter() - rep.t0, 1),
            "checks": rep.checks,
            # für das Verschlanken: was wurde wirklich geladen?
            "vtk_module": sorted(n for n in sys.modules
                                 if n.startswith("vtkmodules.")),
            "dlls": sorted(os.path.basename(p) for p in _loaded_dlls())}
    with open(args.bericht, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("BESTANDEN" if rep.ok else "NICHT BESTANDEN", flush=True)
    return 0 if rep.ok else 1


def _run(rep: Report, shots: str, expected: set[str],
         profil: str | None = None) -> None:
    from PySide6.QtCore import QSettings

    # Einstellungen in eine Wegwerf-Ini statt in die Registry
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      tempfile.mkdtemp(prefix="moptics_ini_"))

    from moptics import available_catalogs, kern
    from moptics.design import analyses, examples, fileio
    from moptics.gui import i18n, views3d
    from moptics.gui.app import application, wait_for_result
    from moptics.gui.main_window import MainWindow

    from moptics import _profil
    demo = _profil.PROFIL == "demo"
    rep.check("Profil", profil is None or _profil.PROFIL == profil,
              f"{_profil.PROFIL} (erwartet {profil or 'beliebig'})")
    if getattr(sys, "frozen", False):
        liz = os.path.join(getattr(sys, "_MEIPASS", ""), "Lizenzen")
        need = ("LIESMICH.txt", "LGPL-3.0.txt", "GPL-3.0.txt",
                "Qt-LGPL-HINWEIS.txt", "Python-LICENSE.txt")
        miss = [n for n in need if not os.path.isfile(os.path.join(liz, n))]
        rep.check("Lizenztexte der Bibliotheken", not miss,
                  f"fehlen: {miss}" if miss else liz)
    rep.check("Rust-Kern geladen", kern.available())
    cats = set(available_catalogs())
    rep.check("Glaskataloge", cats == expected, sorted(cats))
    rep.check("3D (PyVista/VTK) verfügbar", views3d.available())

    def vtk_all():
        # jedes mitgelieferte VTK-Modul muss laden (Abhängigkeiten nach dem
        # Verschlanken vollständig)
        import importlib
        import vtkmodules
        folder = os.path.dirname(vtkmodules.__file__)
        names = sorted(f.split(".")[0] for f in os.listdir(folder)
                       if f.endswith(".pyd"))
        bad = []
        for n in names:
            try:
                importlib.import_module("vtkmodules." + n)
            except Exception as e:  # noqa: BLE001
                bad.append(f"{n}: {e}")
        return not bad, "; ".join(bad) or f"{len(names)} Module"
    if getattr(sys, "frozen", False):
        rep.run("VTK-Module importierbar", vtk_all)

    def kern_matches():
        r = analyses.compute(examples.achromat(),
                             analyses.Settings(extras=False))
        bad = [str(i) for i in r.issues if "unexpected keyword" in str(i)]
        return (r.engine == "kern" and not bad,
                f"engine={r.engine} {bad}")
    rep.run("Kern passt zur Python-Seite", kern_matches)

    app = application()
    app.setQuitOnLastWindowClosed(False)

    for name, make in examples.EXAMPLES.items():
        def one(name=name, make=make):
            win = MainWindow(make())
            win.ask = lambda: True
            win.resize(1400, 900)
            win.show()
            if not wait_for_result(win, 120):
                win.close()
                return False, "kein Ergebnis nach 120 s"
            r = win.result
            info = [f"engine={r.engine}", f"{r.seconds:.2f} s"]
            ok = r.model is not None and r.model.ok and r.spot is not None
            if ok:
                rms = r.spot.fields[0].rms
                ok = math.isfinite(rms)
                info.append(f"RMS Feld 1 = {rms:.4g} {r.spot.unit}")
            win.spot_dock.show()
            win.spot_dock.raise_()
            win.spot_dock.redraw()
            app.processEvents()
            slug = "".join(c for c in name.lower() if c.isalnum())[:20]
            win.spot_dock.grab().save(os.path.join(shots, f"{slug}_spot.png"))
            d = win.layout3d_dock
            d.show()
            d.raise_()
            app.processEvents()
            d.redraw()
            app.processEvents()
            ok3d = d.canvas is not None and d.scene is not None
            if ok3d:
                p = d.export_png(os.path.join(shots, f"{slug}_3d.png"))
                ok3d = bool(p) and os.path.getsize(p) > 5000
                n = sum(len(b.paths) for b in d.scene.rays)
                info.append(f"3D: {type(d.canvas).__name__}, {n} Strahlen")
            else:
                info.append("3D: keine Zeichenfläche: " + d.info.text())
            win.grab().save(os.path.join(shots, f"{slug}_fenster.png"))
            win.close()
            app.processEvents()
            return ok and ok3d, ", ".join(info)
        rep.run(f"Beispiel {name}: Spot und 3D", one)

    def glass_map():
        win = MainWindow(examples.achromat())
        win.ask = lambda: True
        win.show()
        wait_for_result(win, 60)
        win.open_glass_map()
        app.processEvents()
        win.glass_dialog.draw()
        app.processEvents()
        win.glass_dialog.grab().save(os.path.join(shots, "glaskarte.png"))
        win.glass_dialog.close()
        win.close()
        return True
    rep.run("Glaskarte", glass_map)

    def roundtrip():
        p = os.path.join(tempfile.mkdtemp(prefix="moptics_datei_"),
                         "test.mdesign")
        # in der Demo ein kleines System (Bertele ist dort nur lesbar)
        doc = examples.achromat() if demo else examples.bertele()
        fileio.save(doc, p)
        back = fileio.load(p)
        win = MainWindow(back)
        win.ask = lambda: True
        win.show()
        ok = wait_for_result(win, 60) and win.result.model.ok
        win.close()
        return ok, f"{len(back.rows)} Zeilen aus {p}"
    rep.run(".mdesign speichern und laden", roundtrip)

    def demo_limit():
        win = MainWindow(examples.achromat())
        win.ask = lambda: True
        win.show()
        wait_for_result(win, 60)
        for _ in range(4):
            win.table.insert_row()
            app.processEvents()
        n = win.doc.surface_count
        box = win.demo_box
        shown = box is not None and box.isVisible()
        text = box.text() if box is not None else ""
        win.grab().save(os.path.join(shots, "demo_grenze.png"))
        if box is not None:
            box.close()
        win.close()
        return (n == 6 and shown and "6" in text,
                f"{n} Flächen, Hinweis: {text[:120]}")

    def demo_read_only():
        win = MainWindow(examples.bertele())
        win.ask = lambda: True
        win.show()
        # Demo: über der Grenze nur Tabelle, keine Rechnung
        ok = wait_for_result(win, 120) and not win.result.model.ok
        banner = win.demo_banner.isVisible()
        save = win.action_save.isEnabled() or win.action_save_as.isEnabled()
        p = os.path.join(tempfile.mkdtemp(prefix="moptics_demo_"),
                         "bertele.mdesign")
        refused = win.save_as(p) is False and not os.path.exists(p)
        if win.demo_box is not None:
            win.demo_box.close()
        win.grab().save(os.path.join(shots, "demo_nur_lesen.png"))
        win.close()
        return (ok and banner and not save and refused,
                f"rechnet nicht={ok}, Hinweis={banner}, "
                f"Speichern aus={not save}, "
                f"Speichern verweigert={refused}: "
                f"{win.demo_banner.text()[:100]}")

    def demo_kern():
        """Grenze im Rust-Kern: 7 Flächen und 100 Strahlen lehnt er ab,
        Optimierung fehlt, numpy-Durchrechnung fehlt."""
        import numpy as np
        from moptics import AIR, OpticalSystem, Plane, compiled, kern
        k = kern._kern
        info = [f"DEMO={getattr(k, 'DEMO', None)}",
                f"Flächen={getattr(k, 'MAX_SURFACES', None)}",
                f"Strahlen={getattr(k, 'MAX_RAYS', None)}"]
        s = OpticalSystem("Platten")
        for _ in range(9):                     # Objekt, 7 Flächen, Bild
            s.add(Plane(), 5.0, AIR)
        try:
            kern.to_kern(s.compile())
            seven = False
        except kern.KernError as e:
            seven = e.code == "demo_surfaces"
        s2 = OpticalSystem("Platten")
        for _ in range(4):
            s2.add(Plane(), 5.0, AIR)
        try:
            kern.trace(s2.compile(), np.zeros((100, 3)),
                       np.tile([0.0, 0.0, 1.0], (100, 1)))
            rays = False
        except kern.KernError as e:
            rays = e.code == "demo_rays"
        no_opt = not hasattr(k._mod, "optimize")
        no_numpy = not hasattr(compiled, "_hit_sphere")
        info += [f"7 Flächen abgelehnt={seven}", f"100 Strahlen abgelehnt={rays}",
                 f"ohne Optimierung={no_opt}", f"ohne numpy={no_numpy}"]
        return (getattr(k, "DEMO", False) is True and seven and rays
                and no_opt and no_numpy), ", ".join(info)

    if demo:
        rep.run("Demo-Kern: Grenzen fest einkompiliert", demo_kern)
        rep.run("Demo: höchstens 6 Flächen", demo_limit)
        rep.run("Demo: Bertele nur Tabelle, rechnen und speichern nein",
                demo_read_only)

    def english():
        i18n.install("en")
        txt = i18n.tr("3D-Ansicht")
        i18n.install("de")
        return txt != "3D-Ansicht", f"„3D-Ansicht“ → „{txt}“"
    rep.run("Englische Oberfläche (.qm)", english)

    def german_qt():
        from PySide6.QtCore import QCoreApplication
        txt = QCoreApplication.translate("QPlatformTheme", "Cancel")
        return txt != "Cancel", f"Qt „Cancel“ → „{txt}“"
    rep.run("Qt-Übersetzung Deutsch (qtbase_de)", german_qt)


if __name__ == "__main__":
    sys.exit(main())
