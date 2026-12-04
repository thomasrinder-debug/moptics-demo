"""Sprache der Oberfläche, Modus Assistent/Experte und Assistent im Fenster
(GUI_KONZEPT B.15). Qt ohne Bildschirm."""

import os
import re
import xml.etree.ElementTree as ET

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(
        os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from moptics.design import i18n as dt  # noqa: E402
from moptics.design import templates  # noqa: E402
from moptics.design.assistant import build  # noqa: E402
from moptics.gui import i18n  # noqa: E402
from moptics.gui.app import wait_for_result  # noqa: E402
from moptics.gui.assistant import AssistantWizard  # noqa: E402
from moptics.gui.lens_table import COLUMNS  # noqa: E402
from moptics.gui.main_window import CB_KEYS, MainWindow  # noqa: E402

pytestmark = pytest.mark.filterwarnings(
    "ignore:constrained_layout not applied")

TS = i18n.HERE / "designer_en.ts"
QM = i18n.HERE / "designer_en.qm"
FIELD = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")


def _messages():
    root = ET.parse(TS).getroot()
    for m in root.iter("message"):
        tr = m.find("translation")
        yield m.findtext("source") or "", tr


# --- Übersetzungsdatei -----------------------------------------------------
def test_uebersetzung_vollstaendig():
    msgs = list(_messages())
    assert len(msgs) > 300
    offen = [s for s, tr in msgs
             if tr is None or tr.get("type") in ("unfinished", "obsolete")
             or not (tr.text or "").strip()]
    assert offen == []
    assert QM.exists() and QM.stat().st_mtime >= TS.stat().st_mtime - 2


def test_platzhalter_gleich():
    for src, tr in _messages():
        assert sorted(FIELD.findall(src)) == sorted(
            FIELD.findall(tr.text or "")), src


def test_englisch_ohne_umlaute_und_verbotene_woerter():
    verboten = {"en": [], "de": []}
    for e in dt.glossary().values():
        for lang in verboten:
            verboten[lang] += e.get("nicht", {}).get(lang, [])
    # Verweise auf Zemax-Menüs („Zemax Surface Properties“) sind erlaubt
    zemax = re.compile(r"Zemax [^)\n.;,]*")
    for src, tr in _messages():
        en = tr.text or ""
        assert not re.search("[äöüÄÖÜß]", en), en
        for w in verboten["en"]:
            assert w not in zemax.sub("", en), (w, en)
        for w in verboten["de"]:
            assert w not in zemax.sub("", src), (w, src)


def test_zahlen_in_beiden_sprachen():
    assert dt.parse_number("12,5") == dt.parse_number("12.5") == 12.5
    with pytest.raises(ValueError):
        dt.parse_number("1.234,5")
    assert dt.fixed(-1.5, 2, lang="de") == "−1,50"
    assert dt.fixed(-1.5, 2, lang="en") == "−1.50"


# --- Fenster ----------------------------------------------------------------
@pytest.fixture
def win(qtbot):
    i18n.install("de")
    w = MainWindow(templates.lens_and_image())
    w.ask = lambda: True
    qtbot.addWidget(w)
    w.show()
    assert wait_for_result(w)
    yield w
    i18n.install("de")


def test_sprache_zur_laufzeit(win, qtbot):
    doc = win.doc
    win.doc.undo_label  # noqa: B018
    rows = len(doc.rows)
    win.table.insert_row()
    assert len(doc.rows) == rows + 1
    assert win.menuBar().actions()[0].text() == "&Datei"
    new = win.set_language("en")
    qtbot.addWidget(new)
    assert new is not win
    assert new.doc is doc and dt.language() == "en"
    assert new.menuBar().actions()[0].text() == "&File"
    assert new.lang_buttons["en"].isChecked()
    assert wait_for_result(new)
    # Rückgängig-Stapel bleibt
    assert doc.can_undo
    new.undo()
    assert len(doc.rows) == rows
    # Zahlen mit Punkt im Englischen
    assert "," not in new.lbl_f.text()
    back = new.set_language("de")
    qtbot.addWidget(back)
    assert back.menuBar().actions()[0].text() == "&Datei"
    assert back.set_language("de") is back


def test_modus_und_spalten(win):
    cb = [j for j, c in enumerate(COLUMNS) if c[1] in CB_KEYS]
    assert cb
    win.set_mode("assistant", save=False)
    assert win.action_mode_assistant.isChecked()
    assert all(win.table.isColumnHidden(j) for j in cb)
    assert win.action_assistant.shortcut().toString() == "Ctrl+N"
    win.set_mode("expert", save=False)
    assert not any(win.table.isColumnHidden(j) for j in cb)
    assert win.action_new_lens.shortcut().toString() == "Ctrl+N"
    win.set_mode("assistant", save=False)
    win.apply_assistant(build("focusing", {"fold": True}))
    assert not any(win.table.isColumnHidden(j) for j in cb)


def test_modus_wird_gemerkt(monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from moptics.gui import main_window as mw
    s = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    monkeypatch.setattr(i18n, "settings", lambda: s)
    monkeypatch.delenv("MOPTICS_MODE", raising=False)
    monkeypatch.setenv("QT_QPA_PLATFORM", "windows")    # Speichern zulassen
    assert mw.saved_mode() == "assistant"               # erster Start
    s.setValue("modus", "expert")
    assert mw.saved_mode() == "expert"
    monkeypatch.setenv("MOPTICS_MODE", "assistant")
    assert mw.saved_mode() == "assistant"


def test_assistent_im_fenster(win, qtbot):
    dlg = AssistantWizard(win, "kepler")
    qtbot.addWidget(dlg)
    dlg.show()
    for _ in range(3):
        dlg.next()
    dlg.accept()
    assert dlg.document is not None
    title = win.doc.title
    win.apply_assistant(dlg.document)
    assert wait_for_result(win)
    assert win.doc.assistant["task"] == "kepler"
    assert win.path is None
    assert win.result.model.characteristics.afocal
    assert "Kepler" in win.action_undo.text()
    assert win.action_assistant_edit.isEnabled()
    win.undo()
    assert win.doc.title == title


def test_assistent_vorbelegt(win, qtbot):
    win.apply_assistant(build("focusing", {"focal_length": 80.0}))
    a = win.doc.assistant
    dlg = AssistantWizard(win, a["task"], a["inputs"])
    qtbot.addWidget(dlg)
    dlg.show()
    assert dlg.currentId() >= 1
    while dlg.currentId() < 3:
        dlg.next()
    dlg.accept()
    assert dlg.document.assistant["inputs"]["focal_length"] == 80.0


def test_assistent_englisch(win, qtbot):
    i18n.install("en")
    dlg = AssistantWizard(win, "collimator")
    qtbot.addWidget(dlg)
    dlg.show()
    assert dlg.windowTitle() == "New System – Assistant"
    dlg.next()
    dlg.next()
    dlg.next()
    dlg.accept()
    assert dlg.document is not None


def test_rueckfrage_eigene_knoepfe(win):
    win.doc.title = "Test"
    box = win._discard_box()
    texts = [b.text() for b in box.buttons()]
    assert set(texts) == {"Speichern", "Nicht speichern", "Abbrechen"}
    i18n.install("en")
    box = win._discard_box()
    assert {b.text() for b in box.buttons()} == {"Save", "Don't Save",
                                                 "Cancel"}
    assert "Test" in box.text()
