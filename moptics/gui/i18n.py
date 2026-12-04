"""Sprache der Oberfläche (Qt) – GUI_KONZEPT B.15.6.

Konvention für alle Module in ``moptics/gui``:

- Sichtbare Texte stehen deutsch im Code und laufen durch ``tr("…")``
  aus diesem Modul. ``pyside6-lupdate`` findet diese Aufrufe (leerer
  Kontext) und schreibt sie nach ``gui/uebersetzung/designer_en.ts``.
- Platzhalter mit ``str.format``: ``tr("Fläche {n}").format(n=3)``.
- Texte in Tabellen auf Modulebene werden mit
  ``QT_TRANSLATE_NOOP("", "…")`` markiert und erst bei der Anzeige mit
  ``tr(wert)`` übersetzt.
- Meldungen aus ``moptics.design`` sind :class:`~moptics.design.i18n.Msg`;
  sie übersetzt ``design.i18n`` selbst, nicht Qt.

Werkzeug zum Aktualisieren: ``python -m moptics.gui.i18n_werkzeug``.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication, QLibraryInfo, QLocale, QSettings, QTranslator,
)

from ..design import i18n as dt

HERE = Path(__file__).with_name("uebersetzung")
LANGUAGES = {"de": "Deutsch", "en": "English"}
_translators: list[QTranslator] = []
_lang = "de"


def tr(text: str) -> str:
    """Text der Oberfläche in der eingestellten Sprache."""
    return QCoreApplication.translate("", text)


def language() -> str:
    return _lang


def system_language() -> str:
    """Deutsch, wenn die Systemsprache Deutsch ist, sonst Englisch."""
    return "de" if QLocale.system().language() == QLocale.German else "en"


def settings() -> QSettings:
    """Benutzereinstellungen (Sprache, Modus, Fensteranordnung).

    ``MOPTICS_SETTINGS`` lenkt sie in eine INI-Datei um; die Tests setzen
    das (``tests/conftest.py``), damit sie die echten Einstellungen des
    Benutzers nicht verändern."""
    path = os.environ.get("MOPTICS_SETTINGS")
    if path:
        return QSettings(path, QSettings.IniFormat)
    return QSettings("HAW Kiel", "moptics Designer")


def saved_language() -> str:
    """Zuletzt gewählte Sprache; beim ersten Start die Systemsprache.
    ``MOPTICS_LANG`` (de/en) geht vor (Tests, Bildschirmfotos)."""
    env = os.environ.get("MOPTICS_LANG")
    if env in LANGUAGES:
        return env
    v = settings().value("sprache", "")
    return v if v in LANGUAGES else system_language()


def save_language(lang: str) -> None:
    settings().setValue("sprache", lang)


def install(lang: str) -> None:
    """Sprache setzen: Qt-Übersetzer tauschen, ``design.i18n`` umstellen,
    Zahlen in ``QLocale`` passend. Fenster müssen danach neu aufgebaut
    werden (MainWindow.set_language)."""
    global _lang
    if lang not in LANGUAGES:
        raise ValueError(f"Sprache {lang!r} unbekannt")
    app = QCoreApplication.instance()
    for t in _translators:
        if app is not None:
            app.removeTranslator(t)
    _translators.clear()
    if app is not None:
        qt_dir = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        if lang == "en":
            t = QTranslator()
            if t.load(str(HERE / "designer_en.qm")):
                app.installTranslator(t)
                _translators.append(t)
        else:
            t = QTranslator()
            if t.load(f"qtbase_{lang}", qt_dir):
                app.installTranslator(t)
                _translators.append(t)
    _lang = lang
    dt.set_language(lang)
    QLocale.setDefault(QLocale(QLocale.German if lang == "de"
                               else QLocale.English))


def fmt_number(s: str) -> str:
    """Fertig formatierte Zahl (Punkt) in die Schreibweise der Sprache."""
    return dt.decimal(s)


__all__ = ["LANGUAGES", "fmt_number", "install", "language", "save_language",
           "saved_language", "settings", "system_language", "tr"]
