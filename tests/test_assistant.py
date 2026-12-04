"""Assistent „Neues System“ (moptics.design.assistant), ohne Qt."""

import math

import pytest

from moptics.design import i18n
from moptics.design.analyses import Settings, compute
from moptics.design.assistant import TASKS, build, normalize, validate
from moptics.design.assistant.tasks import light_sources, parse_numbers
from moptics.design.document import MIRROR

TOL = 1e-3          # relativ: Brennweite auf 0,1 %


def _run(doc):
    r = compute(doc, Settings())
    assert r.model.ok, [str(i) for i in r.issues]
    assert not [i for i in r.issues if i.level == "Fehler"]
    lost = [fs.n_total - fs.n_ok for fs in r.spot.fields]
    assert lost == [0] * len(lost), lost
    return r.model.characteristics


def test_sieben_aufgaben():
    assert list(TASKS) == ["collimator", "focusing", "achromat", "kepler",
                           "galilean", "magnifier", "newton"]


@pytest.mark.parametrize("tid", list(TASKS))
def test_startsystem_rechnet(tid):
    doc = build(tid)
    c = _run(doc)
    v = normalize(TASKS[tid], {})
    assert doc.assistant["task"] == tid
    assert doc.assistant["inputs"]["source"] == v["source"]
    if tid in ("collimator", "focusing", "achromat"):
        assert c.efl == pytest.approx(v["focal_length"], rel=TOL)
    elif tid == "magnifier":
        assert c.efl == pytest.approx(250.0 / v["magnification"], rel=TOL)
        assert doc.system.afocal
    elif tid == "newton":
        assert c.efl == pytest.approx(v["diameter"] * v["f_number"],
                                      rel=TOL)
    else:
        assert c.afocal and doc.system.afocal
        sign = 1.0 if tid == "galilean" else -1.0
        assert c.matrix[1, 1] == pytest.approx(sign * v["magnification"],
                                               rel=TOL)


@pytest.mark.parametrize("tid", ["kepler", "galilean"])
def test_fernrohr_mit_realen_linsen(tid):
    doc = build(tid, {"lenses": "real"})
    c = _run(doc)
    assert c.afocal
    sign = 1.0 if tid == "galilean" else -1.0
    assert c.matrix[1, 1] == pytest.approx(sign * 5.0, rel=1e-2)


def test_achromat_blendenzahl_und_farbe():
    doc = build("achromat", {"aperture": "f_number", "f_number": 4.0})
    c = _run(doc)
    assert doc.system.aperture_type == "FNUM"
    assert c.f_number == pytest.approx(4.0, rel=TOL)
    assert len(doc.system.wavelengths) == 3


def test_kollimator_na_aus_divergenz():
    doc = build("collimator", {"divergence": 30.0, "focal_length": 8.0})
    _run(doc)
    assert doc.system.aperture_type == "NA"
    assert doc.system.aperture_value == pytest.approx(
        math.sin(math.radians(15.0)), rel=1e-6)
    assert doc.system.wavelengths[0][0] == pytest.approx(0.650)


@pytest.mark.parametrize("tid", [t for t in TASKS if TASKS[t].fold])
def test_strahlengang_falten(tid):
    plain = _run(build(tid))
    doc = build(tid, {"fold": True, "fold_distance": 20.0})
    c = _run(doc)
    kinds = [r.kind for r in doc.rows]
    assert kinds.count("COORDBRK") == 2
    assert any(r.glass.value == MIRROR for r in doc.rows)
    if not plain.afocal:
        assert c.efl == pytest.approx(plain.efl, rel=1e-9)


def test_falten_nicht_hinter_dem_bild():
    with pytest.raises(ValueError, match="Faltspiegel"):
        build("focusing", {"fold": True, "fold_distance": 500.0})


def test_eingaben_komma_und_punkt():
    v = normalize(TASKS["focusing"], {"focal_length": "12,5",
                                      "field_angles": "0; 2,5; 5"})
    assert v["focal_length"] == 12.5
    assert v["field_angles"] == (0.0, 2.5, 5.0)
    assert parse_numbers("1.5;2") == (1.5, 2.0)


def test_pruefung_der_eingaben():
    t = TASKS["focusing"]
    assert validate(t, {}) == []
    assert validate(t, {"focal_length": 0})
    assert validate(t, {"glass": "XYZ-GIBTS-NICHT"})
    assert validate(t, {"field_angles": "0; 1; 2; 3"})
    assert validate(t, {"aperture": "f_number", "f_number": 0.2})
    assert validate(t, {"focal_length": "1.234,5"})
    with pytest.raises(ValueError):
        build("focusing", {"focal_length": -5})


def test_lichtquellen():
    src = light_sources()
    assert {"hene", "ld650", "ld780", "ndyag", "visible"} <= set(src)
    doc = build("focusing", {"source": "visible"})
    assert [w for w, _ in doc.system.wavelengths] == pytest.approx(
        [0.4861327, 0.5875618, 0.6562725])
    assert doc.system.primary == 1


def test_texte_beider_sprachen():
    for task in TASKS.values():
        for lang in ("de", "en"):
            i18n.set_language(lang)
            try:
                assert task.name and task.summary and task.description
                for inp in task.all_inputs():
                    assert inp.label
                    for c in inp.choices:
                        assert inp.choice_label(c)
            finally:
                i18n.set_language("de")
    i18n.set_language("en")
    try:
        assert TASKS["kepler"].name == "Keplerian Telescope"
    finally:
        i18n.set_language("de")


def test_eingaben_in_der_datei(tmp_path):
    from moptics.design import fileio
    doc = build("focusing", {"focal_length": "80", "field_angles": "0; 3"})
    p = tmp_path / "a.mdesign"
    fileio.save(doc, p)
    text = p.read_text(encoding="utf-8")
    assert '"assistant"' in text and '"focusing"' in text
    back = fileio.load(p)
    assert back.assistant["task"] == "focusing"
    assert back.assistant["inputs"]["focal_length"] == 80.0
    assert back.assistant["inputs"]["field_angles"] == (0.0, 3.0)
    again = build("focusing", back.assistant["inputs"])
    assert again.rows[1].radius.value == pytest.approx(doc.rows[1].radius.value)
    # Datei ohne Assistent bleibt wie bisher
    plain = fileio.to_dict(build("focusing"))
    plain.pop("assistant")
    assert fileio.from_dict(plain).assistant is None
