"""Oberfläche moptics Designer (PySide6 + matplotlib).

Start: ``python -m moptics.gui [datei.mdesign | --beispiel Achromat]``.
Konzept: ``GUI_KONZEPT.md`` Abschnitt B.7. Die Optik steckt in
:mod:`moptics.design`; dieses Paket zeigt nur an und ändert das Dokument
über dessen Befehle.
"""


def main(argv=None) -> int:
    from .app import main as _main
    return _main(argv)
