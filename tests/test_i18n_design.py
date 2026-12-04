"""Kataloge der Texte in ``moptics.design`` (GUI_KONZEPT B.15.6, B.15.7).

Prüft: jeder Schlüssel hat Deutsch und Englisch, gleiche Platzhalter in
beiden Sprachen, alle im Code verwendeten Schlüssel existieren, keine
verbotenen Wörter des Glossars, keine Umlaute im Englischen, Kernmeldungen
und Strahlstatus vollständig.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from moptics import kern
from moptics.design import i18n
from moptics.design.i18n import Msg

DESIGN = Path(i18n.__file__).parent
FIELD = re.compile(r"\{(g:)?([A-Za-z_][A-Za-z0-9_.]*)(![rsa])?(:[^{}]*)?\}")

# Codes aus kern/ERGEBNIS_K7.md, Abschnitt „Fehlermeldungen: übersetzbar“
KERN_CODES = (
    "placement_invalid", "object_placement", "cb_after_fold", "cb_aperture",
    "cb_media", "fold_placement", "no_surface", "placement_shape",
    "placement_order", "after_mode", "fold_not_dummy", "fold_tilted",
    "fold_legacy", "fold_axis", "fold_angle", "reverse_range",
    "reverse_unsupported",
)


@pytest.fixture(autouse=True)
def _sprache():
    old = i18n.language()
    yield
    i18n.set_language(old)


def _fields(pattern: str):
    values, terms = set(), set()
    for m in FIELD.finditer(pattern):
        if m.group(1):
            terms.add(m.group(2))
        else:
            values.add((m.group(2), m.group(4) or ""))
    return values, terms


def _dummy(pattern: str) -> dict:
    out = {}
    for (name, spec) in _fields(pattern)[0]:
        out[name] = 1.5 if spec else "x"
    return out


def test_jeder_schluessel_hat_de_und_en():
    cat = i18n.catalog()
    assert len(cat) > 100
    for key, entry in cat.items():
        assert entry.get("de", "").strip(), key
        assert entry.get("en", "").strip(), key


def test_platzhalter_gleich_und_glossar_bekannt():
    gl = i18n.glossary()
    for key, entry in i18n.catalog().items():
        v_de, t_de = _fields(entry["de"])
        v_en, t_en = _fields(entry["en"])
        assert v_de == v_en, key
        # Namen der Parameter von Msg/text sind als Platzhalter verboten
        assert not {n for n, _ in v_de} & {"key", "lang"}, key
        for term in t_de | t_en:
            assert term in gl, (key, term)


def test_alle_texte_lassen_sich_setzen():
    for key, entry in i18n.catalog().items():
        values = _dummy(entry["de"])
        for lang in i18n.LANGUAGES:
            s = i18n.text(key, lang, **values)
            assert "{" not in s, (key, lang, s)


def test_kein_umlaut_im_englischen():
    for key, entry in i18n.catalog().items():
        en = i18n.text(key, "en", **_dummy(entry["de"]))
        assert not re.search("[äöüÄÖÜß]", en), (key, en)


def test_keine_verbotenen_woerter():
    forbidden = {"de": [], "en": []}
    for e in i18n.glossary().values():
        for lang in forbidden:
            forbidden[lang] += e.get("nicht", {}).get(lang, [])
    for key, entry in i18n.catalog().items():
        for lang, words in forbidden.items():
            s = i18n.text(key, lang, **_dummy(entry["de"]))
            for w in words:
                assert w not in s, (key, lang, w)


def _used_keys() -> set[str]:
    """Schlüssel, die im Code von ``design`` als Text stehen: Aufrufe von
    Msg/t/text und Zeichenketten der Form „bereich.schlüssel“ (auch in
    Tabellen). f-Strings zählen nicht."""
    prefixes = {k.split(".", 1)[0] for k in i18n.catalog()}
    lit = re.compile(r'(?<![fFrRbB])"((?:%s)\.[A-Za-z0-9_.]+)"'
                     % "|".join(sorted(prefixes)))
    call = re.compile(r'\b(?:Msg|t|text)\(\s*"([^"]+)"')
    keys = set()
    for p in DESIGN.glob("*.py"):
        src = p.read_text(encoding="utf-8")
        keys |= set(lit.findall(src)) | set(call.findall(src))
    return keys


def test_verwendete_schluessel_existieren():
    keys = _used_keys()
    assert len(keys) > 100
    cat = i18n.catalog()
    missing = sorted(k for k in keys if k not in cat)
    assert not missing, missing


def test_alle_kerncodes_im_katalog():
    cat = i18n.catalog()
    for code in KERN_CODES:
        assert f"kern.{code}" in cat, code


def test_kern_message():
    e = kern.KernError("no_surface", "Fläche 3 gibt es nicht.", surface=3)
    i18n.set_language("de")
    m = i18n.kern_message(e)
    assert isinstance(m, Msg) and m == "Fläche 3 gibt es nicht."
    assert m.render("en") == "Surface 3 does not exist."
    # unbekannter Code und Klartext: auf Englisch mit Zusatz
    for exc in (kern.KernError("neu", "Etwas ging schief."),
                ValueError("Etwas ging schief.")):
        m = i18n.kern_message(exc)
        assert m == "Etwas ging schief."
        assert m.render("en") == ("Etwas ging schief. (message from the "
                                  "computing core)")
    # Werte passen nicht zum Katalogtext: Klartext
    m = i18n.kern_message(kern.KernError("no_surface", "Text"))
    assert m == "Text"
    # Meldung aus design bleibt erhalten
    m = i18n.kern_message(ValueError(Msg("extras.no_model")))
    assert m.key == "extras.no_model"


def test_strahlstatus_wie_kern():
    for code, txt in kern.STATUS_TEXT.items():
        assert i18n.ray_status(code).render("de") == txt
    assert i18n.ray_status(kern.VIGNETTED, 3).render("de") == \
        "vignettiert an Fläche 3"
    assert i18n.ray_status(kern.VIGNETTED, 3).render("en") == \
        "vignetted at surface 3"
    assert i18n.ray_status(kern.OK, 3).render("de") == "ok"
    assert i18n.ray_status(77, 2).render("de") == "Status 77 an Fläche 2"


# ---------------------------------------------------------------------------
# Verhalten im Dokument
# ---------------------------------------------------------------------------
def test_meldungen_und_rueckgaengig_in_beiden_sprachen():
    from moptics.design import templates
    from moptics.design.solve import resolve
    doc = templates.lens_and_image()
    doc.set_value("s2", "thickness", "2,5")
    assert doc.undo_label == "thickness 2"
    assert doc.row("s2").thickness.value == 2.5
    doc.set_comment("s2", "hinten")
    label = doc.undo_label
    assert label == "Kommentar 2" and label.render("en") == "Comment 2"
    with pytest.raises(ValueError) as ei:
        doc.set_value("s2", "thickness", "1.234,5")
    assert "Dezimalzeichen" in str(ei.value)
    i18n.set_language("en")
    with pytest.raises(ValueError) as ei:
        doc.set_value("s2", "thickness", math.inf)
    assert str(ei.value) == "Infinite thickness is only allowed for the object."
    doc.set_system(aperture_type="NA")
    issues = resolve(doc).issues
    assert any(i == "Aperture type NA requires an object at a finite "
               "distance." for i in (x.text for x in issues))
    assert any(i.text.render("de") == "Aperturtyp NA verlangt ein endliches "
               "Objekt." for i in issues)


def test_zahlen_in_meldungen_mit_komma():
    from moptics.design import templates
    from moptics.design.analyses import compute
    from moptics.design import reports
    doc = templates.lens_and_image()
    doc.set_value("s1", "thickness", 0.3)
    i18n.set_language("de")
    texts = [f.text for f in reports.system_check(compute(doc))]
    thin = next(t for t in texts if "Mittendicke" in t)
    assert "0,300 mm < 0,5 mm" in thin
    assert "0.300 mm < 0.5 mm" in thin.render("en")
    assert "centre thickness" in thin.render("en")
