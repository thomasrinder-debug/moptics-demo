"""Lizenztexte der mitgelieferten Bibliotheken für das Windows-Paket sammeln.

Aufruf aus ``moptics_designer.spec`` (Build-venv): ``sammeln(ziel)`` legt
unter ``ziel`` je Paket einen Ordner mit dessen Lizenzdateien an (aus den
``*.dist-info``-Daten), dazu die Lizenz von Python, die Texte von LGPL 3 und
GPL 3 für Qt for Python (PySide6, shiboken6) und eine Übersicht
``LIESMICH.txt``. Werkzeuge, die nur zum Bauen dienen, fehlen.
"""

from __future__ import annotations

import importlib.metadata as md
import shutil
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
# nur für den Bau, nicht im Programmordner
NUR_BAU = {"pip", "setuptools", "wheel", "maturin", "pyinstaller",
           "pyinstaller-hooks-contrib", "altgraph", "pefile",
           "pywin32-ctypes"}
QT = {"pyside6-essentials", "pyside6", "shiboken6"}
STICHWORTE = ("LICEN", "COPYING", "NOTICE", "AUTHORS")

QT_HINWEIS = """\
Qt for Python (PySide6, shiboken6) und die Qt-Bibliotheken
==========================================================

Der moptics Designer nutzt Qt for Python und Qt unter der GNU Lesser General
Public License, Version 3 (LGPL-3.0, Text in LGPL-3.0.txt, sie verweist auf
GPL-3.0.txt). Die Bibliotheken liegen unverändert und als eigene Dateien im
Programmordner (_internal\\PySide6, _internal\\shiboken6); sie lassen sich
durch andere, kompatible Fassungen ersetzen.

Quelltext von Qt und Qt for Python: https://code.qt.io und
https://download.qt.io/official_releases/QtForPython/
Version im Paket: {versionen}

moptics Designer uses Qt for Python and Qt under the GNU Lesser General Public
License, version 3. The libraries are included unmodified as separate files
and can be replaced. Source code: see the links above.
"""


def _norm(name: str) -> str:
    return name.lower().replace("_", "-")


def sammeln(ziel: str | Path) -> Path:
    ziel = Path(ziel)
    if ziel.exists():
        shutil.rmtree(ziel)
    ziel.mkdir(parents=True)
    zeilen = ["Lizenzen der Bibliotheken im moptics Designer",
              "Licenses of the libraries included in moptics Designer", "",
              f"{'Paket':32} {'Version':14} Lizenz", "-" * 78]
    qt_versionen = []
    gesehen = set()
    for d in sorted(md.distributions(),
                    key=lambda d: _norm(d.metadata["Name"] or "")):
        name = d.metadata["Name"] or ""
        n = _norm(name)
        if not n or n in NUR_BAU or n in gesehen:
            continue
        gesehen.add(n)
        lic = (d.metadata.get("License-Expression")
               or (d.metadata.get("License") or "").splitlines()[0:1])
        if isinstance(lic, list):
            lic = lic[0] if lic else ""
        lic = (lic or "siehe Ordner")[:40]
        dateien = [f for f in (d.files or [])
                   if ".dist-info" in str(f)
                   and any(k in f.name.upper() for k in STICHWORTE)]
        ordner = ziel / f"{name}-{d.version}"
        for f in dateien:
            quelle = Path(d.locate_file(f))
            if quelle.is_file():
                rel = Path(*f.parts[1:]) if len(f.parts) > 1 else Path(f.name)
                t = ordner / rel
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(quelle, t)
        if n in QT:
            qt_versionen.append(f"{name} {d.version}")
            lic = "LGPL-3.0 (siehe Qt)"
        zeilen.append(f"{name:32} {d.version:14} {lic}")
    py = Path(sys.base_prefix) / "LICENSE.txt"
    if py.is_file():
        shutil.copy2(py, ziel / "Python-LICENSE.txt")
        zeilen.append(f"{'Python':32} {sys.version.split()[0]:14} PSF-2.0")
    for f in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        shutil.copy2(HIER / "lizenzen" / f, ziel / f)
    (ziel / "Qt-LGPL-HINWEIS.txt").write_text(
        QT_HINWEIS.format(versionen=", ".join(qt_versionen) or "?"),
        encoding="utf-8")
    zeilen += ["", "Qt for Python: Qt-LGPL-HINWEIS.txt, LGPL-3.0.txt, "
               "GPL-3.0.txt"]
    (ziel / "LIESMICH.txt").write_text("\n".join(zeilen) + "\n",
                                       encoding="utf-8")
    return ziel


if __name__ == "__main__":
    print(sammeln(sys.argv[1] if len(sys.argv) > 1 else "Lizenzen"))
