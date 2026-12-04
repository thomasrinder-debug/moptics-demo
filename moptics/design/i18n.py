"""Sprache der Meldungen und Texte in ``moptics.design`` (ohne Qt).

Texte stehen nicht im Code, sondern in TOML-Katalogen unter
``design/data/i18n/*.toml``, je Schlüssel Deutsch und Englisch
nebeneinander (GUI_KONZEPT B.15.6)::

    [solve.pickup_missing]
    de = "Pickup-Quelle {quelle} existiert nicht."
    en = "Pickup source {quelle} does not exist."

``t(key, **werte)`` liefert den Text in der eingestellten Sprache.
Zahlen (``float``) setzt ``t`` mit :func:`num` in der Schreibweise der
Sprache ein; ``{g:id}`` setzt den Glossarbegriff ein
(``design/data/glossar.toml``).

:class:`Msg` ist ein ``str`` mit Schlüssel und Werten. So bleiben
Vergleiche und ``in``-Abfragen auf Meldungen gültig, und die Oberfläche
kann eine Meldung nach dem Umschalten der Sprache neu setzen
(:func:`render`).
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

LANGUAGES = ("de", "en")
DATA = Path(__file__).with_name("data")
_lang = "de"
_catalog: dict[str, dict[str, str]] | None = None
_glossary: dict[str, dict] | None = None

_FIELD = re.compile(r"\{(g:)?([A-Za-z_][A-Za-z0-9_.]*)(![rsa])?(:[^{}]*)?\}")


# ---------------------------------------------------------------------------
# Sprache
# ---------------------------------------------------------------------------
def set_language(lang: str) -> None:
    """Sprache für alle folgenden Texte: "de" oder "en"."""
    global _lang
    if lang not in LANGUAGES:
        raise ValueError(f"Sprache {lang!r} unbekannt, erlaubt: "
                         f"{', '.join(LANGUAGES)}")
    _lang = lang


def language() -> str:
    return _lang


# ---------------------------------------------------------------------------
# Kataloge
# ---------------------------------------------------------------------------
def _flatten(prefix: str, table: dict, out: dict, origin: str) -> None:
    if "de" in table or "en" in table:
        if prefix in out:
            raise ValueError(f"Schlüssel {prefix} doppelt ({origin})")
        out[prefix] = {k: v for k, v in table.items()
                       if isinstance(v, str)}
        return
    for k, v in table.items():
        if isinstance(v, dict):
            _flatten(f"{prefix}.{k}" if prefix else k, v, out, origin)


def load_catalog(folder: Path | None = None) -> dict[str, dict[str, str]]:
    """Alle Kataloge zusammengeführt: Schlüssel → {"de": …, "en": …}.

    Der Dateiname ist nicht Teil des Schlüssels; die Abschnitte tragen
    ihren Bereich selbst (``[solve.…]``)."""
    out: dict[str, dict[str, str]] = {}
    folder = folder or DATA / "i18n"
    for p in sorted(folder.glob("*.toml")):
        with open(p, "rb") as f:
            _flatten("", tomllib.load(f), out, p.name)
    return out


def catalog() -> dict[str, dict[str, str]]:
    global _catalog
    if _catalog is None:
        _catalog = load_catalog()
    return _catalog


def glossary() -> dict[str, dict]:
    """Glossar: id → Eintrag (de, en, zemax, zeichen, iso, nicht, …)."""
    global _glossary
    if _glossary is None:
        with open(DATA / "glossar.toml", "rb") as f:
            _glossary = {k: v for k, v in tomllib.load(f).items()
                         if isinstance(v, dict)}
    return _glossary


def term(gid: str, lang: str | None = None) -> str:
    """Fachbegriff aus dem Glossar in der Sprache ``lang``."""
    e = glossary()[gid]
    return e[lang or _lang]


def reload() -> None:
    """Kataloge neu lesen (nach Änderungen an den TOML-Dateien)."""
    global _catalog, _glossary
    _catalog = None
    _glossary = None


# ---------------------------------------------------------------------------
# Zahlen
# ---------------------------------------------------------------------------
def decimal(s: str, lang: str | None = None) -> str:
    """Dezimalpunkt einer fertig formatierten Zahl für die Sprache setzen
    (Deutsch: Komma). Minus wird zum Minuszeichen „−“."""
    s = s.replace("-", "−")
    if (lang or _lang) == "de":
        s = s.replace(".", ",")
    return s


def num(v, digits: int = 4, unit: str = "", lang: str | None = None) -> str:
    """Zahl mit ``digits`` gültigen Ziffern in der Schreibweise der Sprache;
    ∞ für unendlich, „–“ für None."""
    if v is None:
        return "–"
    v = float(v)
    if math.isinf(v):
        s = "∞" if v > 0 else "−∞"
    elif math.isnan(v):
        s = "–"
    else:
        s = decimal(f"{v:.{digits}g}", lang)
    return f"{s} {unit}" if unit else s


def fixed(v, decimals: int = 3, unit: str = "",
          lang: str | None = None) -> str:
    """Zahl mit fester Zahl von Nachkommastellen (Tabellen, Berichte)."""
    if v is None:
        return "–"
    v = float(v)
    if math.isinf(v):
        s = "∞" if v > 0 else "−∞"
    else:
        s = decimal(f"{v:.{decimals}f}", lang)
    return f"{s} {unit}" if unit else s


def parse_number(text) -> float:
    """Zahl aus einer Eingabe. Komma und Punkt sind beide Dezimalzeichen;
    Tausendertrennzeichen gibt es nicht („1.234,5“ ist ein Fehler).
    ∞, inf und Infinity stehen für unendlich."""
    if isinstance(text, (int, float)):
        return float(text)
    s = str(text).strip().replace("−", "-").replace(" ", "")
    low = s.lower().lstrip("+")
    if low in ("inf", "infinity", "∞"):
        return math.inf
    if low in ("-inf", "-infinity", "-∞"):
        return -math.inf
    if s.count(",") + s.count(".") > 1:
        raise ValueError(t("input.two_separators", text=str(text)))
    try:
        return float(s.replace(",", "."))
    except ValueError:
        raise ValueError(t("input.not_a_number", text=str(text))) from None


# ---------------------------------------------------------------------------
# Texte
# ---------------------------------------------------------------------------
def _value(v, lang: str) -> str:
    if isinstance(v, Msg):
        return v.render(lang)
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return num(v, lang=lang)
    return str(v)


def text(key: str, lang: str | None = None, **values) -> str:
    """Wie :func:`t`, aber mit fester Sprache."""
    lang = lang or _lang
    entry = catalog().get(key)
    if entry is None:
        raise KeyError(f"Text {key!r} fehlt im Katalog")
    pattern = entry.get(lang) or entry.get("de", key)

    def sub(m: re.Match) -> str:
        if m.group(1):
            return term(m.group(2), lang)
        name, conv, spec = m.group(2), m.group(3), m.group(4)
        if name not in values:
            raise KeyError(f"Text {key!r}: Wert {name!r} fehlt")
        v = values[name]
        if spec and isinstance(v, (int, float)) and not isinstance(v, bool):
            s = format(v, spec[1:])
            return decimal(s, lang) if isinstance(v, float) else s
        return _value(v, lang)

    return _FIELD.sub(sub, pattern)


def t(key: str, **values) -> str:
    """Text zum Schlüssel in der eingestellten Sprache."""
    return text(key, None, **values)


class Msg(str):
    """Übersetzbarer Text: ``str`` in der Sprache beim Erzeugen, dazu
    ``key`` und ``values`` zum Neusetzen in einer anderen Sprache."""

    key: str
    values: dict

    def __new__(cls, key: str, **values):
        obj = super().__new__(cls, text(key, None, **values))
        obj.key = key
        obj.values = values
        return obj

    def render(self, lang: str | None = None) -> str:
        return text(self.key, lang, **self.values)

    def __reduce__(self):
        return (_rebuild, (self.key, self.values))


def _rebuild(key, values):
    return Msg(key, **values)


def render(s, lang: str | None = None) -> str:
    """Text in der gewünschten Sprache: :class:`Msg` wird neu gesetzt,
    gewöhnliche Strings bleiben, wie sie sind."""
    if isinstance(s, Msg):
        return s.render(lang)
    return str(s)


LEVELS = ("Fehler", "Warnung", "Hinweis")


def level_text(level: str, lang: str | None = None) -> str:
    """Stufe einer Meldung ("Fehler", "Warnung", "Hinweis") zur Anzeige.
    Intern bleiben die deutschen Wörter die Codes."""
    key = {"Fehler": "level.error", "Warnung": "level.warning",
           "Hinweis": "level.note"}.get(level)
    return text(key, lang) if key else level


# ---------------------------------------------------------------------------
# Meldungen des Rechenkerns
# ---------------------------------------------------------------------------
def kern_message(exc) -> str:
    """Text einer Ausnahme aus Kern oder Rechnung für eine Meldung.

    :class:`moptics.kern.KernError` mit bekanntem Code wird zum Katalogtext
    ``kern.<code>``. Trägt die Ausnahme schon eine :class:`Msg` (Meldungen
    aus ``design``), bleibt diese. Sonst erscheint der Klartext, auf
    Englisch mit dem Zusatz „(message from the computing core)“."""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and f"kern.{code}" in catalog():
        try:
            return Msg(f"kern.{code}", **dict(getattr(exc, "values", {})))
        except (KeyError, ValueError, IndexError):
            pass                      # Werte passen nicht: Klartext
    if isinstance(exc, BaseException) and exc.args \
            and isinstance(exc.args[0], Msg):
        return exc.args[0]
    if isinstance(exc, Msg):
        return exc
    return Msg("kern.raw", text=str(exc))


# Strahlstatus wie moptics.kern (OK … GRATING_ORDER, STOPPED_UNKNOWN)
_STATUS_KEYS = {0: "ok", 1: "missed", 2: "total_reflection",
                3: "vignetted", 4: "invalid", 5: "inactive",
                6: "grating_order", 255: "stopped_unknown"}


def ray_status(status, surface=None) -> str:
    """Strahlstatus als Text wie ``TraceResult.status_text``, z. B.
    „vignettiert an Fläche 3“ (Schlüssel ``kern.status.*``)."""
    s = int(status)
    key = _STATUS_KEYS.get(s)
    base = (Msg(f"kern.status.{key}") if key
            else Msg("kern.status.unknown", status=s))
    if s in (0, 5) or surface is None:
        return base
    return Msg("kern.status.at_surface", status=base, surface=int(surface))


__all__ = ["LANGUAGES", "LEVELS", "Msg", "catalog", "decimal", "fixed",
           "glossary", "kern_message", "language", "level_text",
           "load_catalog", "num", "parse_number", "ray_status", "reload",
           "render", "set_language", "t", "term", "text"]
