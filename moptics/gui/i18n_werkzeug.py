"""Übersetzung der Oberfläche pflegen (GUI_KONZEPT B.15.6).

Aufrufe (im Ordner ``TOL/moptics``)::

    python -m moptics.gui.i18n_werkzeug update     # Texte sammeln (.ts)
    python -m moptics.gui.i18n_werkzeug fill X.json  # Übersetzungen eintragen
    python -m moptics.gui.i18n_werkzeug release    # .qm erzeugen
    python -m moptics.gui.i18n_werkzeug alles      # update + release
    python -m moptics.gui.i18n_werkzeug offen      # fehlende Übersetzungen

``designer_en.ts`` ist die Quelle der englischen Texte; bearbeiten mit
``pyside6-linguist`` oder über ``fill`` aus einer JSON-Datei
``{"deutscher Text": "English text", …}``. Die ``.qm`` wird mit
ausgeliefert.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

GUI = Path(__file__).parent
TS = GUI / "uebersetzung" / "designer_en.ts"
QM = TS.with_suffix(".qm")


def _tool(name: str) -> str:
    exe = Path(sys.executable).with_name(f"pyside6-{name}.exe")
    if exe.exists():
        return str(exe)
    found = shutil.which(f"pyside6-{name}")
    if not found:
        raise SystemExit(f"pyside6-{name} nicht gefunden")
    return found


def sources() -> list[str]:
    return sorted(str(p) for p in GUI.glob("*.py")
                  if p.name not in ("i18n_werkzeug.py",))


def update() -> None:
    TS.parent.mkdir(exist_ok=True)
    subprocess.run([_tool("lupdate"), "-no-obsolete", "-source-language",
                    "de_DE", "-target-language", "en_GB", *sources(),
                    "-ts", str(TS)], check=True)


def entries(path: Path = TS):
    """(context, source, translation-Element) je Eintrag."""
    tree = ET.parse(path)
    for ctx in tree.getroot().iter("context"):
        name = ctx.findtext("name") or ""
        for msg in ctx.iter("message"):
            yield name, msg.findtext("source") or "", msg.find("translation")


def fill(json_path: str) -> int:
    data = json.loads(Path(json_path).read_text(encoding="utf-8"))
    tree = ET.parse(TS)
    n = 0
    for msg in tree.getroot().iter("message"):
        src = msg.findtext("source") or ""
        tr = msg.find("translation")
        if src in data and data[src]:
            tr.text = data[src]
            tr.attrib.pop("type", None)
            n += 1
    _write(tree)
    return n


def _write(tree) -> None:
    ET.indent(tree, "    ")
    body = ET.tostring(tree.getroot(), encoding="unicode")
    TS.write_text('<?xml version="1.0" encoding="utf-8"?>\n'
                  '<!DOCTYPE TS>\n' + body + "\n", encoding="utf-8")


def release() -> None:
    subprocess.run([_tool("lrelease"), str(TS), "-qm", str(QM)], check=True)


def missing() -> list[str]:
    out = []
    for _, src, tr in entries():
        if tr is None or not (tr.text or "").strip() or \
                tr.get("type") in ("unfinished", "vanished", "obsolete"):
            if tr is not None and tr.get("type") in ("vanished", "obsolete"):
                continue
            out.append(src)
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "alles"
    if cmd == "update":
        update()
    elif cmd == "fill":
        print(fill(argv[1]), "Übersetzungen eingetragen")
    elif cmd == "release":
        release()
    elif cmd == "alles":
        update()
        release()
    elif cmd == "offen":
        m = missing()
        for s in m:
            print(s)
        print(len(m), "offen")
        return 1 if m else 0
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
