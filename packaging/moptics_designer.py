"""Startdatei des Windows-Pakets (PyInstaller).

``moptics-designer.exe [datei.mdesign]`` startet die Oberfläche wie
``python -m moptics.gui``. ``moptics-designer.exe --rauchtest BERICHT.json``
läuft den Rauchtest aus ``rauchtest.py`` (nur für den Bau, siehe
packaging/README.md).
"""

from __future__ import annotations

import os
import sys

# pyvistaqt nutzt QtPy; ohne Vorgabe sucht QtPy zuerst PyQt5.
os.environ.setdefault("QT_API", "pyside6")


def _streams() -> None:
    """Ohne Konsole (windowed) sind stdout/stderr None; print und
    Warnungen würden dann abstürzen."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def main() -> int:
    _streams()
    if len(sys.argv) > 1 and sys.argv[1] == "--rauchtest":
        import rauchtest
        return rauchtest.main(sys.argv[2:])
    from moptics.gui.app import main as gui_main
    return gui_main()


if __name__ == "__main__":
    sys.exit(main())
