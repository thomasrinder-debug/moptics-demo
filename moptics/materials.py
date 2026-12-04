"""Materialien und Glaskataloge.

Brechzahl n(λ) für Gläser aus Zemax-AGF-Katalogen, Luft nach Ciddor,
Vakuum und Materialien mit konstanter Brechzahl. Wellenlängen in µm.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

import numpy as np

# Fraunhofer-Linien in µm
WL_D = 0.5875618  # Helium d
WL_F = 0.4861327  # Wasserstoff F
WL_C = 0.6562725  # Wasserstoff C

_DATA_DIR = Path(__file__).parent / "data" / "glass"

FORMULA_NAMES = {
    1: "Schott",
    2: "Sellmeier1",
    3: "Herzberger",
    4: "Sellmeier2",
    5: "Conrady",
    6: "Sellmeier3",
    7: "HandbookOfOptics1",
    8: "HandbookOfOptics2",
    9: "Sellmeier4",
    10: "Extended",
    11: "Sellmeier5",
    12: "Extended2",
    13: "Extended3",
}


# ---------------------------------------------------------------------------
# Dispersionsformeln (Zemax-Nummern), alle vektorisiert über λ in µm
# ---------------------------------------------------------------------------
def _schott(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    iw2 = 1.0 / w2
    n2 = c[0] + c[1] * w2 + iw2 * (c[2] + iw2 * (c[3] + iw2 * (c[4] + iw2 * c[5])))
    return np.sqrt(n2)


def _sellmeier1(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    n2 = (1.0 + c[0] * w2 / (w2 - c[1]) + c[2] * w2 / (w2 - c[3])
          + c[4] * w2 / (w2 - c[5]))
    return np.sqrt(n2)


def _herzberger(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    L = 1.0 / (w2 - 0.028)
    return c[0] + c[1] * L + c[2] * L * L + c[3] * w2 + c[4] * w2**2 + c[5] * w2**3


def _sellmeier2(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    n2 = 1.0 + c[0] + c[1] * w2 / (w2 - c[2] ** 2) + c[3] / (w2 - c[4] ** 2)
    return np.sqrt(n2)


def _conrady(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    return c[0] + c[1] / wl + c[2] / wl**3.5


def _sellmeier3(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    n2 = 1.0 + sum(c[2 * i] * w2 / (w2 - c[2 * i + 1]) for i in range(4))
    return np.sqrt(n2)


def _handbook1(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    return np.sqrt(c[0] + c[1] / (w2 - c[2]) - c[3] * w2)


def _handbook2(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    return np.sqrt(c[0] + c[1] * w2 / (w2 - c[2]) - c[3] * w2)


def _sellmeier4(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    return np.sqrt(c[0] + c[1] * w2 / (w2 - c[2]) + c[3] * w2 / (w2 - c[4]))


def _extended(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    iw2 = 1.0 / w2
    n2 = c[0] + c[1] * w2
    n2 = n2 + iw2 * (c[2] + iw2 * (c[3] + iw2 * (
        c[4] + iw2 * (c[5] + iw2 * (c[6] + iw2 * c[7])))))
    return np.sqrt(n2)


def _sellmeier5(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    n2 = 1.0 + sum(c[2 * i] * w2 / (w2 - c[2 * i + 1]) for i in range(5))
    return np.sqrt(n2)


def _extended2(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    iw2 = 1.0 / w2
    n2 = c[0] + c[1] * w2 + iw2 * (c[2] + iw2 * (c[3] + iw2 * (c[4] + iw2 * c[5])))
    n2 = n2 + c[6] * w2**2 + c[7] * w2**3
    return np.sqrt(n2)


def _extended3(c: np.ndarray, wl: np.ndarray) -> np.ndarray:
    w2 = wl * wl
    iw2 = 1.0 / w2
    n2 = c[0] + c[1] * w2 + c[2] * w2**2
    n2 = n2 + iw2 * (c[3] + iw2 * (c[4] + iw2 * (
        c[5] + iw2 * (c[6] + iw2 * (c[7] + iw2 * c[8])))))
    return np.sqrt(n2)


FORMULAS: dict[int, Callable[[np.ndarray, np.ndarray], np.ndarray]] = {
    1: _schott,
    2: _sellmeier1,
    3: _herzberger,
    4: _sellmeier2,
    5: _conrady,
    6: _sellmeier3,
    7: _handbook1,
    8: _handbook2,
    9: _sellmeier4,
    10: _extended,
    11: _sellmeier5,
    12: _extended2,
    13: _extended3,
}


# ---------------------------------------------------------------------------
# Materialklassen
# ---------------------------------------------------------------------------
class Material:
    """Basisklasse: ``material(wl)`` liefert n für Wellenlängen in µm.

    ``relative_to_air`` kennzeichnet Katalogwerte, die auf Luft bezogen sind
    (Zemax-AGF: 20 °C, 1 atm). Beim Kompilieren eines Systems werden solche
    Werte mit n_Luft(λ) nach Ciddor in absolute Brechzahlen umgerechnet, so
    dass ein Glas in Luft wieder genau den Katalogwert als Verhältnis n/n_Luft
    hat. Andernfalls zählt die Luft doppelt (Brennweite um 0,03 % zu lang).
    """

    relative_to_air: bool = False

    # ``name`` setzen die Unterklassen (kein Klassenattribut, sonst erbt die
    # dataclass Glass einen Vorgabewert).

    def __call__(self, wl):
        raise NotImplementedError

    @property
    def nd(self) -> float:
        return float(self(WL_D))

    @property
    def nF(self) -> float:
        return float(self(WL_F))

    @property
    def nC(self) -> float:
        return float(self(WL_C))

    @property
    def vd(self) -> float:
        """Abbe-Zahl (nd − 1)/(nF − nC); inf ohne Dispersion."""
        dn = self.nF - self.nC
        return (self.nd - 1.0) / dn if dn != 0.0 else float("inf")

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name!r})"


class ConstantIndex(Material):
    """Material ohne Dispersion, z. B. n = 1,5 für Lehrbeispiele."""

    def __init__(self, n: float, name: str | None = None):
        self.n = float(n)
        self.name = name if name is not None else f"n={n}"

    def __call__(self, wl):
        return np.full_like(np.asarray(wl, dtype=float), self.n)


class _Vacuum(Material):
    name = "VACUUM"

    def __call__(self, wl):
        return np.ones_like(np.asarray(wl, dtype=float))


class _Air(Material):
    """Luft nach Ciddor (15 °C, 101325 Pa), portiert aus SpecialMaterialCatalog.m."""

    name = "AIR"

    def __call__(self, wl):
        x = np.asarray(wl, dtype=float)
        ix2 = x**-2.0
        return 1.0 + 0.05792105 / (238.0185 - ix2) + 0.00167917 / (57.362 - ix2)


VACUUM = _Vacuum()
AIR = _Air()


@dataclass(eq=False)
class Glass(Material):
    """Glas aus einem AGF-Katalog mit Dispersionsformel nach Zemax-Nummer."""

    name: str
    formula: int
    coefficients: np.ndarray
    wl_min: float = 0.0
    wl_max: float = float("inf")
    nd_catalog: float = float("nan")
    vd_catalog: float = float("nan")
    catalog: str = ""
    comment: str = ""
    relative_to_air: bool = True

    def absolute(self, wl):
        """Absolute Brechzahl n_rel · n_Luft(λ) (Ciddor), wie sie der Tracer nutzt."""
        return self(wl) * AIR(wl)

    def __call__(self, wl):
        f = FORMULAS.get(self.formula)
        if f is None:
            raise ValueError(
                f"Glas {self.name!r}: Dispersionsformel {self.formula} "
                f"({FORMULA_NAMES.get(self.formula, 'unbekannt')}) "
                "wird nicht unterstützt."
            )
        wl = np.asarray(wl, dtype=float)
        return f(self.coefficients, wl)

    def __repr__(self) -> str:
        return (
            f"Glass({self.name!r}, {FORMULA_NAMES.get(self.formula, self.formula)}, "
            f"nd={self.nd:.5f}, vd={self.vd:.2f})"
        )


# ---------------------------------------------------------------------------
# AGF-Leser
# ---------------------------------------------------------------------------
def _floats(tokens: list[str]) -> list[float]:
    out = []
    for tok in tokens:
        try:
            out.append(float(tok))
        except ValueError:
            out.append(float("nan"))
    return out


def parse_agf(path: str | os.PathLike) -> dict[str, Glass]:
    """Liest einen Zemax-AGF-Katalog.

    Ausgewertet werden die Zeilen ``NM`` (Name, Formelnummer, nd, vd),
    ``CD`` (Koeffizienten) und ``LD`` (Wellenlängenbereich). Encoding latin-1;
    BOM, führende Leerzeichen und Zeilenenden werden toleriert.
    """
    path = Path(path)
    glasses: dict[str, Glass] = {}
    current: Glass | None = None
    with open(path, encoding="latin-1") as fh:
        for raw in fh:
            line = raw.lstrip("﻿\xef\xbb\xbf \t").rstrip()
            if not line:
                continue
            tag = line[:2].upper()
            tokens = line[2:].split()
            if tag == "NM" and tokens:
                try:
                    formula = int(float(tokens[1])) if len(tokens) > 1 else 0
                except ValueError:
                    formula = 0
                vals = _floats(tokens[3:5])
                nd = vals[0] if len(vals) > 0 else float("nan")
                vd = vals[1] if len(vals) > 1 else float("nan")
                current = Glass(
                    name=tokens[0],
                    formula=formula,
                    coefficients=np.zeros(10),
                    nd_catalog=nd,
                    vd_catalog=vd,
                    catalog=path.stem,
                )
                glasses[current.name] = current
            elif current is None:
                continue
            elif tag == "CD":
                c = np.array(_floats(tokens), dtype=float)
                c = np.nan_to_num(c)
                if c.size < 10:
                    c = np.concatenate([c, np.zeros(10 - c.size)])
                current.coefficients = c
            elif tag == "LD":
                vals = _floats(tokens)
                if len(vals) >= 2:
                    current.wl_min, current.wl_max = vals[0], vals[1]
            elif tag == "GC":
                current.comment = line[2:].strip()
    return glasses


@lru_cache(maxsize=None)
def _load_catalog(path: str) -> dict[str, Glass]:
    return parse_agf(path)


def available_catalogs() -> list[str]:
    """Namen der mitgelieferten Kataloge (Dateien in ``data/glass``)."""
    return sorted(p.stem for p in _DATA_DIR.glob("*.agf"))


class GlassCatalog:
    """Glaskatalog aus einer AGF-Datei.

    ``GlassCatalog("SCHOTT")`` lädt ``data/glass/SCHOTT.agf``,
    ``GlassCatalog(pfad)`` eine beliebige Datei. Zugriff ``catalog["N-BK7"]``.
    """

    def __init__(self, name_or_path: str | os.PathLike = "SCHOTT"):
        p = Path(name_or_path)
        if not p.exists():
            cand = _DATA_DIR / f"{str(name_or_path).upper()}.agf"
            if not cand.exists():
                raise FileNotFoundError(
                    f"Glaskatalog {name_or_path!r} nicht gefunden. "
                    f"Verfügbar: {', '.join(available_catalogs())}"
                )
            p = cand
        self.path = p
        self.name = p.stem
        self._glasses = _load_catalog(str(p.resolve()))

    def __getitem__(self, name: str) -> Glass:
        try:
            return self._glasses[name]
        except KeyError:
            # tolerant gegenüber Groß-/Kleinschreibung
            for key, g in self._glasses.items():
                if key.upper() == name.upper():
                    return g
            raise KeyError(f"Glas {name!r} nicht im Katalog {self.name}.") from None

    def __contains__(self, name: str) -> bool:
        return name in self._glasses

    def __len__(self) -> int:
        return len(self._glasses)

    def __iter__(self):
        return iter(self._glasses.values())

    def names(self) -> list[str]:
        return list(self._glasses.keys())

    def find(self, nd: float | None = None, vd: float | None = None,
             tol: float = 0.01, tol_vd: float = 1.0) -> list[Glass]:
        """Einfache Suche: |nd − nd0| ≤ tol und |vd − vd0| ≤ tol_vd."""
        out = []
        for g in self._glasses.values():
            try:
                if nd is not None and abs(g.nd - nd) > tol:
                    continue
                if vd is not None and abs(g.vd - vd) > tol_vd:
                    continue
            except ValueError:
                continue
            out.append(g)
        return out

    def __repr__(self) -> str:
        return f"GlassCatalog({self.name!r}, {len(self)} Gläser)"
