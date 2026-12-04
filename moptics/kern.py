"""Anbindung an den Rechenkern in Rust (``moptics._kern``).

Der Kern rechnet dieselbe Durchrechnung wie :func:`moptics.compiled.
trace_compiled`, aber parallel auf allen Kernen, threadsicher und mit einem
Status je Strahl. Fehlt das kompilierte Modul, rechnet diese Schicht mit der
numpy-Fassung weiter (Referenz und Fallback); der Status ist dann nur
„ok“, „inaktiv“ oder „gestoppt, Grund unbekannt“.

Bau des Moduls: ``kern/bauen.py`` (siehe ``kern/README.md``).

Beispiel::

    from moptics import kern
    cs = system.compile(wavelengths)
    res = kern.trace(cs, p, d, wl_index)
    res.p, res.status, res.status_text()
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

from .compiled import CompiledSystem

try:  # pragma: no cover - hängt vom Bau ab
    from . import _kern
except ImportError:  # pragma: no cover
    _kern = None

# Status je Strahl (wie RayStatus in moptics-core)
OK = 0
MISSED = 1
TOTAL_REFLECTION = 2
VIGNETTED = 3
INVALID = 4
INACTIVE = 5
GRATING_ORDER = 6         # K9a: Gitterordnung nicht ausbreitungsfähig
STOPPED_UNKNOWN = 255     # nur numpy-Fallback

STATUS_TEXT = {
    OK: "ok",
    MISSED: "Fläche verfehlt",
    TOTAL_REFLECTION: "Totalreflexion",
    VIGNETTED: "vignettiert",
    INVALID: "ungültige Zahlen",
    INACTIVE: "nicht gestartet",
    GRATING_ORDER: "Gitterordnung nicht ausbreitungsfähig",
    STOPPED_UNKNOWN: "gestoppt (Grund unbekannt, numpy)",
}


class KernError(ValueError):
    """Fehler mit fester Fehlerart (``code``) und Werten (``values``, z. B.
    ``surface``), damit die Oberfläche den Text übersetzen kann (K7). Der
    deutsche Klartext bleibt die Meldung. Ist ein ``ValueError``; alter
    Code, der ``ValueError`` fängt, läuft unverändert weiter."""

    def __init__(self, code: str, text: str, **values):
        super().__init__(text)
        self.code = code
        self.values = values


_CODE = re.compile(r"^\[(\w+)((?: \w+=[^\] ]+)*)\] ")


def _num(v: str):
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


def _coded(err: Exception) -> Exception:
    """Meldung des Kerns ``[code key=wert …] Text`` → :class:`KernError`;
    andere Meldungen bleiben, wie sie sind."""
    m = _CODE.match(str(err))
    if not m:
        return err
    vals = dict(kv.split("=", 1) for kv in m.group(2).split())
    return KernError(m.group(1), str(err)[m.end():],
                     **{k: _num(v) for k, v in vals.items()})


class _CodedKern:
    """Hülle um das Modul ``_kern`` (K9a): Funktionen, die mit einer
    codierten Meldung ``[code …]`` scheitern, werfen :class:`KernError`.
    Klassen (``System``, ``Setup``) und andere Attribute bleiben, wie sie
    sind."""

    def __init__(self, mod):
        self._mod = mod

    def __getattr__(self, name):
        obj = getattr(self._mod, name)
        if not callable(obj) or isinstance(obj, type):
            return obj

        def call(*args, **kwargs):
            try:
                return obj(*args, **kwargs)
            except ValueError as e:
                c = _coded(e)
                if c is e:
                    raise
                raise c from None
        call.__name__ = name
        call.__doc__ = obj.__doc__
        return call


if _kern is not None:
    _kern = _CodedKern(_kern)


def available() -> bool:
    """Ist das kompilierte Modul vorhanden?"""
    return _kern is not None


def max_threads() -> int:
    """Threads im Standard-Pool des Kerns (1 ohne Kern)."""
    return _kern.max_threads() if _kern is not None else 1


def _inverse(x: np.ndarray) -> np.ndarray:
    """1/x mit 1/∞ = 0 (Krümmung aus Radius, Brechkraft aus Brennweite)."""
    x = np.asarray(x, dtype=float)
    with np.errstate(divide="ignore"):
        out = np.where(np.isinf(x), 0.0, 1.0 / x)
    if not np.all(np.isfinite(out)):
        raise ValueError("Radius bzw. Brennweite 0 ist nicht zulässig.")
    return out


def _real(x, name: str) -> np.ndarray:
    """Reelles float-Array; komplexe Werte werden abgelehnt (B12)."""
    a = np.asarray(x)
    if np.iscomplexobj(a):
        raise ValueError(f"{name}: komplexe Werte sind nicht zulässig.")
    if a.dtype == object:
        if any(isinstance(v, complex) for v in a.ravel()):
            raise ValueError(f"{name}: komplexe Werte sind nicht zulässig.")
    return np.asarray(a, dtype=float)


def _int_array(x, name: str, upper: int) -> np.ndarray:
    """Ganzzahlige Indizes 0 … upper − 1; Bruchzahlen, komplexe Werte und
    Indizes außerhalb werden abgelehnt (B12)."""
    a = np.asarray(x)
    if np.iscomplexobj(a) or a.dtype == object or a.dtype.kind == "b":
        raise ValueError(f"{name}: ganze Zahlen erwartet.")
    if a.dtype.kind == "f":
        if not np.all(np.isfinite(a)) or np.any(a != np.round(a)):
            raise ValueError(f"{name}: ganze Zahlen erwartet, nicht {a}.")
    elif a.dtype.kind not in "iu":
        raise ValueError(f"{name}: ganze Zahlen erwartet.")
    a = a.astype(np.int64)
    if a.size and (a.min() < 0 or a.max() >= upper):
        raise ValueError(f"{name}: Index außerhalb 0 … {upper - 1}.")
    return a


def _int(x, name: str, upper: int | None = None) -> int:
    """Ein ganzzahliger Wert (ohne Bruchteil), optional < upper."""
    a = np.asarray(x)
    if a.ndim != 0:
        raise ValueError(f"{name}: eine ganze Zahl erwartet.")
    return int(_int_array(a, name, upper if upper is not None
                          else np.iinfo(np.int64).max))


def to_kern(cs: CompiledSystem):
    """CompiledSystem → unveränderliches ``_kern.System``.

    Der Kern rechnet mit Krümmung c = 1/r und Brechkraft φ = 1/f. Das
    Ergebnis ist eine Momentaufnahme; Änderungen am CompiledSystem danach
    (z. B. ``set_thickness``) erfordern einen neuen Aufruf.
    """
    if _kern is None:
        raise RuntimeError("moptics._kern ist nicht gebaut (kern/bauen.py).")
    try:
        return _new_system(cs)
    except ValueError as e:
        raise _coded(e) from None


def _new_system(cs: CompiledSystem):
    try:
        return _new_system_raw(cs)
    except ValueError as e:          # z. B. [demo_surfaces …] im Demo-Kern
        c = _coded(e)
        if c is e:
            raise
        raise c from None


def _new_system_raw(cs: CompiledSystem):
    return _kern.System(
        cs.kind.astype(np.int64).tolist(),
        _inverse(cs.radius).tolist(),
        np.asarray(cs.conic, dtype=float).tolist(),
        _inverse(cs.focal).tolist(),
        cs.ap_kind.astype(np.int64).tolist(),
        np.asarray(cs.ap_a, dtype=float).tolist(),
        np.asarray(cs.ap_b, dtype=float).tolist(),
        np.asarray(cs.thickness, dtype=float).tolist(),
        np.asarray(cs.R, dtype=float).reshape(-1).tolist(),
        np.asarray(cs.decenter, dtype=float).reshape(-1).tolist(),
        np.asarray(cs.shift_only, dtype=bool).tolist(),
        np.asarray(cs.fold, dtype=bool).tolist(),
        int(cs.n_wl),
        np.asarray(cs.n, dtype=float).reshape(-1).tolist(),
        **_placements(cs),
        **_params(cs),
    )


def _params(cs: CompiledSystem) -> dict:
    """K9a: Zusatzwerte je Fläche (Gitter, ABCD) und die Wellenlängen
    für die Gitter.

    moptics-Wellenlängen sind wie in Zemax Luftwellenlängen (Katalog-
    konvention), die Brechzahlen im Kern absolut (Luft nach Ciddor). Der
    Kern rechnet die Gittergleichung mit absoluten Brechzahlen und der
    Vakuumwellenlänge; übergeben wird daher λ·n_Luft(λ). So gilt in Luft
    genau sin θ = M λ T wie in Zemax."""
    from .materials import AIR
    wl = _real(cs.wavelengths, "wavelengths").reshape(-1)
    out = {"wavelengths": (wl * np.asarray(AIR(wl), dtype=float)).tolist()}
    params = getattr(cs, "params", None)
    if params is not None:
        out["params"] = _real(params, "params").reshape(-1).tolist()
    return out


def check_opd(system_or_cs) -> None:
    """:class:`KernError` ``abcd_opd`` (Wert ``surface``), wenn das System
    eine ABCD-Fläche enthält: OPD-Auswertungen (OPD-Fächer, Wellenfront,
    MTF, Zernike) gibt es dann nicht, wie in Zemax (K9a)."""
    from .surfaces import KIND_ABCD
    cs = (system_or_cs if isinstance(system_or_cs, CompiledSystem)
          else system_or_cs.compile())
    hit = np.flatnonzero(np.asarray(cs.kind) == KIND_ABCD)
    if hit.size:
        i = int(hit[0])
        raise KernError("abcd_opd", f"Fläche {i}: Mit ABCD-Fläche gibt es "
                        "keine Wellenfront-/OPD-Auswertung (Phase unbekannt, "
                        "wie Zemax).", surface=i)


def _placements(cs: CompiledSystem) -> dict:
    """K7-Lagen (before, after_mode, after) für ``_kern.System``."""
    before = getattr(cs, "before", None)
    if before is None:
        return {}
    return {
        "before": _real(before, "before").reshape(-1).tolist(),
        "after_mode": np.asarray(cs.after_mode, dtype=np.int64).tolist(),
        "after": _real(cs.after, "after").reshape(-1).tolist(),
    }


@dataclass
class TraceResult:
    """Ergebnis einer Durchrechnung.

    ``p``, ``d`` (N, 3) in den Koordinaten der zuletzt erreichten Fläche,
    ``opl`` (N,), ``status`` (N,) uint8, ``stopped_at`` (N,) Fläche des
    Stopps oder −1, ``history`` (n_surf, N, 3) global oder None.
    """

    p: np.ndarray
    d: np.ndarray
    opl: np.ndarray
    status: np.ndarray
    stopped_at: np.ndarray
    history: np.ndarray | None
    engine: str

    @property
    def alive(self) -> np.ndarray:
        return self.status == OK

    def status_text(self, k: int) -> str:
        """Klartext für Strahl k, z. B. „vignettiert an Fläche 3“."""
        s = int(self.status[k])
        txt = STATUS_TEXT.get(s, f"Status {s}")
        if s not in (OK, INACTIVE):
            txt += f" an Fläche {int(self.stopped_at[k])}"
        return txt

    def as_tuple(self):
        """Wie ``trace_compiled``: (p, d, opl, alive, stopped_at, history)."""
        return (self.p, self.d, self.opl, self.alive,
                self.stopped_at.astype(np.int64), self.history)


def trace(cs: CompiledSystem, p, d, wl_index=None, opl=None, alive=None,
          keep_history: bool = False, threads: int | None = None,
          chunk: int | None = None, engine: str = "auto", kern_system=None,
          kernel: str = "auto") -> TraceResult:
    """Strahlen durch ``cs`` rechnen, im Kern oder mit numpy.

    Eingaben wie :func:`trace_compiled`. ``threads``: Threads des Kerns
    (None = alle Kerne; 1 = im aufrufenden Thread, für viele gleichzeitige
    Aufrufe aus Python-Threads). ``chunk``: Strahlen je Paket (None =
    automatisch). ``engine``: "auto" (Kern, sonst numpy), "kern"
    oder "numpy". ``kern_system``: schon gebautes ``to_kern(cs)``, um den
    Aufbau bei vielen Aufrufen zu sparen. ``kernel``: Rechenweg im Kern,
    "auto" (Strahlpakete mit SIMD, AVX2 wenn vorhanden), "paket-basis"
    (ohne AVX2) oder "skalar" (Strahl für Strahl); alle bitgleich.
    """
    p = np.ascontiguousarray(_real(p, "p").reshape(-1, 3))
    d = np.ascontiguousarray(_real(d, "d").reshape(-1, 3))
    n = len(p)
    if engine not in ("auto", "kern", "numpy"):
        raise ValueError(f"Unbekannte engine {engine!r}.")
    if len(d) != n:
        raise ValueError(f"p hat {n} Strahlen, d {len(d)}.")
    if wl_index is not None:
        wl_index = _int_array(wl_index, "wl_index", cs.n_wl).reshape(-1)
        if wl_index.size not in (1, n):
            raise ValueError(f"wl_index hat {wl_index.size} Werte, "
                             f"erwartet 1 oder {n}.")
        if wl_index.size == 1 and n != 1:
            wl_index = np.full(n, wl_index[0], dtype=np.int64)
    if opl is not None:
        opl = _real(opl, "opl")
    use_kern = engine == "kern" or (engine == "auto" and _kern is not None)

    if not use_kern:
        raise KernError("demo_no_kern", "Die Demo rechnet nur im "
                        "Rechenkern (moptics._kern fehlt oder "
                        "engine='numpy').")

    ks = kern_system if kern_system is not None else to_kern(cs)
    wl = None
    if wl_index is not None and cs.n_wl > 1:
        wl = np.ascontiguousarray(wl_index, dtype=np.int64).reshape(-1)
    if opl is not None:
        opl = np.ascontiguousarray(opl, dtype=float).reshape(-1)
    if alive is not None:
        alive = np.ascontiguousarray(alive, dtype=bool).reshape(-1).view(np.uint8)
    p_out = np.empty((n, 3))
    d_out = np.empty((n, 3))
    opl_out = np.empty(n)
    status = np.empty(n, dtype=np.uint8)
    stopped = np.empty(n, dtype=np.int32)
    hist = np.empty((n, cs.n_surf, 3)) if keep_history else None
    _kern.trace_into(ks, p, d, wl, opl, alive, p_out, d_out, opl_out,
                     status, stopped, hist, threads, chunk, kernel)
    if hist is not None:
        hist = np.ascontiguousarray(hist.transpose(1, 0, 2))
    return TraceResult(p_out, d_out, opl_out, status, stopped, hist, "kern")


@dataclass
class ParaxialData:
    """Ergebnis von :func:`paraxial`; Längen in mm, Winkel als Steigung u.

    Lagen ``z`` aufgefaltet ab Fläche 0. Kardinalpunkte wie
    :class:`moptics.paraxial.CardinalPoints` (None, wenn afokal). Rand- und
    Hauptstrahl: Höhe an Fläche i und Steigung dahinter (Index i), dazu die
    Startwerte vor Fläche 0.
    """

    matrix: np.ndarray          # (2, 2), (y, u)-Konvention
    first: int                  # erste und letzte optisch wirksame Fläche
    last: int
    n_object: float
    n_image: float
    afocal: bool
    c_rel: float                # |C| · Bezugslänge (afokal: < 1e-9)
    cardinal: dict | None       # efl, f_front, bfl, ffl, h, h_prime, …
    z: np.ndarray
    stop: int
    stop_auto: bool
    stop_radius: float
    z_stop: float
    z_ep: float
    d_ep: float
    z_xp: float
    d_xp: float
    y_marginal: np.ndarray
    u_marginal: np.ndarray
    y_chief: np.ndarray
    u_chief: np.ndarray
    marginal_start: tuple
    chief_start: tuple
    f_number: float             # |f'|/D_EP, unendliches Objekt (wie Zemax)
    working_f_number: float     # 1/(2 n' |u'|) bei den Konjugierten
    na_object: float
    na_image: float
    angular_magnification: float
    image_distance: float       # letzter wirksamer Scheitel → Bild
    image_height: float
    warnings: list
    # Rechteckblende bei Float: x getrennt (halbe Breite); sonst wie y
    stop_radius_x: float = math.nan
    d_ep_x: float = math.nan
    # telezentrischer Objektraum: z_ep, d_ep unendlich; u_ep = Steigung des
    # Randstrahls im Objektraum
    telecentric: bool = False
    u_ep: float = math.nan

    @property
    def efl(self) -> float:
        return math.inf if self.cardinal is None else self.cardinal["efl"]


def paraxial(cs: CompiledSystem, aperture=("float",), infinite: bool = True,
             field: float = 0.0, stop: int | None = None, wl_index: int = 0,
             kern_system=None, telecentric: bool = False) -> ParaxialData:
    """Paraxialrechnung im Kern: Systemmatrix, Kardinalpunkte, Blende,
    Pupillen, Rand- und Hauptstrahl, Blendenzahlen, NA, Winkelvergrößerung.

    ``aperture``: ("epd", D), ("fno", F/#), ("float",), ("wfno", F_w),
    ("na", NA) oder ("cone", θ in Grad) wie die Aperturtypen in
    OpticStudio; NA und Öffnungswinkel nur bei endlichem Objekt.
    Rechteckblende bei ("float",): y-Randstrahl und alle meridionalen
    Kenngrößen (F/#, EP, NA) aus der halben Höhe, die x-Richtung getrennt
    aus der halben Breite (``stop_radius_x``, ``d_ep_x``).
    ``telecentric``: telezentrischer Objektraum (EP im Unendlichen).
    ``infinite``: Objekt im Unendlichen
    (``field`` = Feldwinkel in Grad), sonst auf Fläche 0 (``field`` =
    Objekthöhe in mm). ``stop``: Blendenfläche, Vorgabe automatisch.
    ``wl_index``: Spalte der Hauptwellenlänge in ``cs.n``.
    """
    if _kern is None:
        raise RuntimeError("moptics._kern ist nicht gebaut (kern/bauen.py).")
    kind, *val = aperture
    value = float(val[0]) if val else 0.0
    ks = kern_system if kern_system is not None else to_kern(cs)
    stop = None if stop is None else _int(stop, "stop")
    r = _kern.paraxial(ks, str(kind), value, bool(infinite), float(field),
                       stop, _int(wl_index, "wl_index", cs.n_wl),
                       bool(telecentric))
    ym, um = np.array(r["y_marginal"]), np.array(r["u_marginal"])
    yc, uc = np.array(r["y_chief"]), np.array(r["u_chief"])
    return ParaxialData(
        np.array(r["matrix"]).reshape(2, 2), r["first"], r["last"],
        r["n_object"], r["n_image"], r["afocal"], r["c_rel"], r["cardinal"],
        np.array(r["z"]), r["stop"], r["stop_auto"], r["stop_radius"],
        r["z_stop"], r["z_ep"], 2.0 * r["r_ep"], r["z_xp"], 2.0 * r["r_xp"],
        ym[1:], um[1:], yc[1:], uc[1:], (ym[0], um[0]), (yc[0], uc[0]),
        r["f_number"], r["working_f_number"], r["na_object"], r["na_image"],
        r["angular_magnification"], r["image_distance"], r["image_height"],
        list(r["warnings"]), r["stop_radius_x"], 2.0 * r["r_ep_x"],
        bool(r["telecentric"]), r["u_ep"])


def trace_system(system, bundle, keep_history: bool = False, **kw) -> TraceResult:
    """Bequemer Aufruf für ein :class:`OpticalSystem` und ein RayBundle."""
    cs = system.compile(bundle.wavelengths)
    return trace(cs, bundle.p, bundle.d, bundle.wl_index, bundle.opl,
                 bundle.alive, keep_history, **kw)


# ---------------------------------------------------------------------------
# K3: Felder, normierte Koordinaten, Strahlzielung, Analysen
# ---------------------------------------------------------------------------
def setup(aperture=("float",), infinite: bool = True, fields=((0.0, 0.0),),
          wavelengths=(0,), primary: int = 0, field_weights=None,
          wl_weights=None, stop: int | None = None, aiming: str = "off",
          afocal: bool = False, telecentric: bool = False):
    """Systemdaten für die Analysen (wie die Systemdaten in OpticStudio).

    ``fields``: Liste (x, y), Feldwinkel in Grad (``infinite``) oder
    Objekthöhen in mm auf Fläche 0; eine einzelne Zahl gilt als y.
    ``wavelengths``: Spalten von ``cs.n``; ``primary``: Index darin.
    ``aiming``: "off", "paraxial" oder "real". ``afocal``: Bildfehler als
    Winkel in mrad statt Lagen in mm. ``telecentric``: telezentrischer
    Objektraum (nur endliches Objekt). Gewichte: endlich und ≥ 0; Gewicht 0
    schaltet ein Feld bzw. eine Wellenlänge ab (zählt weder zum RMS noch
    zum GEO-Radius), mindestens ein Gewicht je Liste muss > 0 sein.
    """
    if _kern is None:
        raise RuntimeError("moptics._kern ist nicht gebaut (kern/bauen.py).")
    kind, *val = aperture
    value = float(val[0]) if val else 0.0
    fl = [(0.0, float(f)) if np.isscalar(f) else (float(f[0]), float(f[1]))
          for f in fields]
    wls = _int_array(np.atleast_1d(wavelengths), "wavelengths",
                     np.iinfo(np.int64).max).tolist()
    stop = None if stop is None else _int(stop, "stop")
    return _kern.Setup(str(kind), value, bool(infinite), fl,
                       wls, _int(primary, "Hauptwellenlänge primary", len(wls)),
                       None if field_weights is None else list(field_weights),
                       None if wl_weights is None else list(wl_weights),
                       stop, aiming, bool(afocal), bool(telecentric))


def launch(ks, st, hx, hy, px, py, wl_index: int = 0, threads=None):
    """Startstrahlen aus normierten Koordinaten (Arrays gleicher Länge).

    Rückgabe ``p``, ``d`` (N, 3) auf Fläche 0 und ``ok`` (N,) (Zielung
    konvergiert).
    """
    a = [np.broadcast_to(np.asarray(v, dtype=float), np.broadcast(
        hx, hy, px, py).shape).ravel().tolist() for v in (hx, hy, px, py)]
    p, d, ok = _kern.launch(ks, st, *a, _int(wl_index, "wl_index"), threads)
    return (np.array(p).reshape(-1, 3), np.array(d).reshape(-1, 3),
            np.array(ok, dtype=bool))


def aim_info(ks, st) -> dict:
    """Blende, Blendenradius der Zielung, Eintrittspupille, Feldbezug."""
    return dict(_kern.aim_info(ks, st))


def spot(ks, st, sampling: str = "hexapolar", n: int = 6,
         threads=None) -> list[dict]:
    """Spotdiagramme je Feld: ``x``, ``y``, ``ok`` je Wellenlänge als
    Arrays; Schwerpunkt, RMS und GEO um Schwerpunkt und Hauptstrahl."""
    out = _kern.spot(ks, st, sampling, int(n), threads)
    for f in out:
        for w in f["wls"]:
            for k in ("x", "y"):
                w[k] = np.array(w[k])
            w["ok"] = np.array(w["ok"], dtype=bool)
    return out


def ray_fan(ks, st, n: int = 21, threads=None) -> list[dict]:
    """Ray Fans je Feld gegen den Hauptstrahl der Hauptwellenlänge."""
    out = _kern.ray_fan(ks, st, int(n), threads)
    for f in out:
        f["pupil"] = np.array(f["pupil"])
        for w in f["wls"]:
            for k in ("tan_ey", "sag_ex", "sag_ey"):
                w[k] = np.array(w[k])
    return out


def chief_data(ks, st, threads=None) -> list[dict]:
    """Hauptstrahldaten je Feld: Bildort, Richtung, Winkel, paraxiale
    Erwartung, Verzeichnung in %, Durchstoßpunkt in der Blende."""
    return list(_kern.chief_data(ks, st, threads))


# ---------------------------------------------------------------------------
# K4/K6: Zielfunktion, Quick Focus, Optimierung, globale Suche
# ---------------------------------------------------------------------------
# Variablen: (art, fläche, untere, obere) mit art "curvature", "thickness",
# "conic", "power"; Grenzen None = frei.
# Operanden: (name, ziel, gewicht[, fläche]) mit name "efl",
# "image_distance", "fno", "amag", "thickness" und den einseitigen
# Randbedingungen "ctgt", "ctlt" (Mittendicke ≥/≤ ziel), "etgt", "etlt"
# (Randdicke zur Folgefläche ≥/≤ ziel), Residuum max(0, Verletzung).
# Kriterium der Bildgüte: "spot" (RMS radial), "spot_x", "spot_y",
# "wavefront" (RMS-Wellenfront in µm, nicht afokal).
def _ops(operands):
    out = []
    for op in operands:
        name, target, weight, *rest = op
        out.append((str(name), float(target), float(weight),
                    _int(rest[0], "Fläche des Operanden")
                    if rest and rest[0] is not None else None))
    return out


def _vars(variables):
    out = []
    for v in variables:
        kind, surf, *rest = v
        lo = rest[0] if len(rest) > 0 else None
        hi = rest[1] if len(rest) > 1 else None
        out.append((str(kind), _int(surf, "Fläche der Variablen"),
                    None if lo is None else float(lo),
                    None if hi is None else float(hi)))
    return out


def apply_variables(ks, variables, x):
    """Neues ``_kern.System`` mit den Werten ``x`` der Variablen."""
    return _kern.apply_variables(ks, _vars(variables), [float(v) for v in x])


def merit(ks, st, operands=(), rings: int = 3, reference: str = "centroid",
          spot_weight: float = 1.0, penalty: float = 10.0, threads=None,
          criterion: str = "spot"):
    """Zielfunktion: (Wert, Residuen). Wert = sqrt(Σ r²); ohne Operanden
    der gewichtete RMS-Spotradius über alle Felder und Wellenlängen
    (Aperturen übergangen, ausgefallene Strahlen mit Strafwert)."""
    v, r = _kern.merit_function(ks, st, int(rings), reference,
                                float(spot_weight), float(penalty),
                                _ops(operands), threads, criterion)
    return v, np.array(r)


def quick_focus(ks, st, surface: int | None = None, rings: int = 4,
                reference: str = "centroid", threads=None,
                criterion: str = "spot") -> dict:
    """Dicke nach ``surface`` (Standard: vor der Bildebene) so stellen, dass
    das Kriterium minimal wird (Brent): "spot" (RMS-Spotradius), "spot_x",
    "spot_y" oder "wavefront" (RMS-Wellenfront). ``system`` im Ergebnis ist
    das neue ``_kern.System``."""
    surface = None if surface is None else _int(surface, "surface")
    return dict(_kern.quick_focus(ks, st, surface, int(rings), reference,
                                  threads, criterion))


def optimize(ks, st, variables, operands=(), rings: int = 3,
             reference: str = "centroid", spot_weight: float = 1.0,
             penalty: float = 10.0, max_iter: int = 100, tol: float = 1e-10,
             callback=None, threads=None, criterion: str = "spot") -> dict:
    """Lokale Optimierung (Levenberg-Marquardt, Grenzen durch Projektion,
    Jacobi-Matrix parallel). ``callback(iteration, merit, x)`` je
    Iteration, Rückgabe False bricht ab. Strg+C bricht nach der laufenden
    Iteration ab (KeyboardInterrupt), auch ohne ``callback``."""
    return dict(_kern.optimize(ks, st, _vars(variables), _ops(operands),
                               int(rings), reference, float(spot_weight),
                               float(penalty), int(max_iter), float(tol),
                               callback, threads, criterion))


def global_search(ks, st, variables, operands=(), starts: int = 16,
                  seed: int = 0, rings: int = 3, reference: str = "centroid",
                  spot_weight: float = 1.0, penalty: float = 10.0,
                  max_iter: int = 100, tol: float = 1e-10,
                  threads=None, criterion: str = "spot") -> list[dict]:
    """Multistart: Startsystem plus ``starts`` Zufallsstarts in den Grenzen
    (alle Variablen brauchen Grenzen), Läufe parallel, deterministisch über
    ``seed``. Ergebnis nach Merit sortiert, ``start`` 0 = Startsystem.
    Strg+C bricht ab (KeyboardInterrupt)."""
    return [dict(r) for r in _kern.global_search(
        ks, st, _vars(variables), _ops(operands), int(starts), int(seed),
        int(rings), reference, float(spot_weight), float(penalty),
        int(max_iter), float(tol), threads, criterion)]


# ---------------------------------------------------------------------------
# K7: globale Lagen, Faltspiegel, Umdrehen von Gruppen
# ---------------------------------------------------------------------------
@dataclass
class GlobalVertex:
    """Lage einer Fläche gegenüber der Bezugsfläche (Zemax: Global Vertex):
    p_bezug = offset + rotation @ p_lokal; die Spalten von ``rotation`` sind
    die lokalen Achsen x̂, ŷ, ẑ in Bezugskoordinaten."""

    rotation: np.ndarray
    offset: np.ndarray


def global_vertices(system_or_cs, reference: int = 0) -> list[GlobalVertex]:
    """Lage und Orientierung jeder Fläche gegenüber Fläche ``reference``.

    Bei einem Koordinatenbruch enthält die Lage dessen Transformation; ist
    die Bezugsfläche ein Koordinatenbruch, gilt das System nach seiner
    Transformation (wie Zemax). Nimmt ein ``OpticalSystem``, ein
    ``CompiledSystem`` oder ein ``_kern.System``. Ohne Kern rechnet numpy
    mit denselben Formeln.
    """
    obj = system_or_cs
    if hasattr(obj, "compile"):
        obj = obj.compile()
    if isinstance(obj, CompiledSystem):
        n = obj.n_surf
        _check_reference(reference, n)
        ref = _int(reference, "reference", n)
        if _kern is not None:
            obj = to_kern(obj)
        else:
            glob = obj.global_transforms()
            Gr, gr = glob[ref]
            return [GlobalVertex(Gr.T @ G, Gr.T @ (g - gr)) for G, g in glob]
    _check_reference(reference, obj.n_surf)
    ref = _int(reference, "reference", obj.n_surf)
    return [GlobalVertex(np.array(r).reshape(3, 3), np.array(o))
            for r, o in obj.global_vertices(ref)]


def _check_reference(reference, n: int) -> None:
    """Bezugsfläche außerhalb 0 … n − 1 → ``KernError`` ``no_surface``
    (R3-06); Nicht-Ganzzahlen prüft danach ``_int``."""
    try:
        r = int(reference)
    except (TypeError, ValueError):
        return
    if r == reference and not 0 <= r < n:
        raise KernError("no_surface", f"Fläche {r} gibt es nicht.",
                        surface=r)


def _flip_tilt(t):
    """Kippwinkel nach einem zusätzlichen Spiegel: Um x und y wechselt das
    Vorzeichen, um z nicht (Spiegelung an der lokalen xy-Ebene)."""
    return (-t[0], -t[1], t[2])


def _flip_placement(pl):
    from .system import Placement
    if not isinstance(pl, Placement):
        return pl
    return Placement(pl.decenter, _flip_tilt(pl.tilt), pl.order)


def _flip_surface(surf):
    """Kopie mit negiertem Radius (Krümmung gegen das lokale z)."""
    import copy

    from .surfaces import CoordinateBreak
    out = copy.copy(surf)
    if isinstance(surf, CoordinateBreak):
        out.tilt = _flip_tilt(surf.tilt)
    elif math.isfinite(getattr(surf, "radius", math.inf)):
        out.radius = -surf.radius
    return out


def _copy_system(system, entries):
    from .system import OpticalSystem
    new = OpticalSystem(system.name, system.ambient)
    new.entries = entries
    new._touch()
    return new


def add_fold_mirror(system, surface: int, angle: float = 90.0,
                    axis: str = "x"):
    """Faltspiegel einfügen wie Zemax' Werkzeug „Add Fold Mirror“.

    Die ebene Dummy-Fläche ``surface`` (``Plane`` ohne Kippung, mit Dicke
    t) wird zu: Koordinatenbruch (Kippung angle/2 um ``axis``, Dicke 0),
    Spiegel (Apertur der Fläche, Dicke 0), Koordinatenbruch (angle/2,
    Dicke −t). Alle folgenden Dicken und Radien wechseln das Vorzeichen,
    Kippungen um x und y ebenso. ``angle`` ist der Winkel zwischen
    einfallendem und reflektiertem Strahl in Grad. Gibt ein neues
    ``OpticalSystem`` zurück; das Bild bleibt gleich.
    """
    import dataclasses

    from .surfaces import KIND_PLANE, CoordinateBreak, Mirror
    k = _int(surface, "surface", len(system.entries))
    e = system.entries[k]
    if e.surface.kind != KIND_PLANE or k == 0 or k == len(system.entries) - 1:
        raise KernError("fold_not_dummy", "Faltfläche muss eine ebene "
                        "Dummy-Fläche (Plane) zwischen Objekt und Bild "
                        "sein.", surface=k)
    if any(e.tilt) or any(e.decenter) or e.fold or e.before or e.after:
        raise KernError("fold_tilted", "Faltfläche darf nicht gekippt sein.",
                        surface=k)
    if any(x.fold for x in system.entries[k:]):
        raise KernError("fold_legacy", "Hinter der Faltfläche steht "
                        "fold=True; bitte die Zemax-Schreibweise (negative "
                        "Dicken) verwenden.", surface=k)
    if axis not in ("x", "y"):
        raise KernError("fold_axis", "axis muss 'x' oder 'y' sein.",
                        value=axis)
    a = float(angle) / 2.0
    if not (math.isfinite(a) and 0.0 < abs(a) < 90.0):
        raise KernError("fold_angle", "angle muss zwischen 0 und 180 Grad "
                        "liegen.", value=float(angle))
    tilt = (a, 0.0, 0.0) if axis == "x" else (0.0, a, 0.0)
    E = dataclasses.replace
    out = [E(x) for x in system.entries[:k]]
    mat = e.material
    out.append(E(e, surface=CoordinateBreak(tilt=tilt, name="Falt-CB 1"),
                 thickness=0.0, material=mat))
    out.append(E(e, surface=Mirror(e.surface.aperture, e.surface.name),
                 thickness=0.0, material=mat))
    out.append(E(e, surface=CoordinateBreak(tilt=tilt, name="Falt-CB 2"),
                 thickness=-e.thickness, material=mat))
    for x in system.entries[k + 1:]:
        out.append(E(x, surface=_flip_surface(x.surface),
                     thickness=-x.thickness, tilt=_flip_tilt(x.tilt),
                     before=_flip_placement(x.before),
                     after=_flip_placement(x.after)))
    return _copy_system(system, out)


def reverse_elements(system, first: int, last: int):
    """Flächen ``first`` … ``last`` umdrehen wie Zemax' „Reverse Elements“.

    Radien werden negiert, die Reihenfolge der Flächen, die Dicken
    dazwischen und die Medien gespiegelt; die Dicke vor der Gruppe und die
    nach ihrer letzten Fläche bleiben. Arbeitet auch hinter Spiegeln
    (negative Dicken, Zemax-Schreibweise). Spiegel, Koordinatenbrüche,
    Kippungen und Faltungen innerhalb der Gruppe lehnt es ab (Zemax: „may
    not work correctly“). Gibt ein neues ``OpticalSystem`` zurück.
    """
    import dataclasses

    from .surfaces import KIND_COORD_BREAK
    n = len(system.entries)
    i0 = _int(first, "first", n)
    i1 = _int(last, "last", n)
    if not 0 < i0 < i1:
        raise KernError("reverse_range", "Bereich: 0 < first < last "
                        "erwartet.", first=i0, last=i1)
    group = system.entries[i0:i1 + 1]
    for j, x in enumerate(group, i0):
        if (x.surface.reflective or x.surface.kind == KIND_COORD_BREAK
                or x.surface.kind >= 8          # Gitter, ABCD (K9a)
                or any(x.tilt) or any(x.decenter) or x.fold
                or x.before is not None or x.after is not None):
            raise KernError("reverse_unsupported", f"Fläche {j} "
                            f"({x.name}): Spiegel, Koordinatenbrüche und "
                            "Kippungen in der Gruppe werden nicht "
                            "umgedreht.", surface=j)
    E = dataclasses.replace
    m = i1 - i0
    out = [E(x) for x in system.entries[:i0]]
    for j in range(m + 1):
        src = system.entries[i1 - j]
        if j < m:
            gap = system.entries[i1 - j - 1]
            t, mat = gap.thickness, gap.material
        else:
            t = system.entries[i1].thickness
            mat = system.entries[i1].material
        out.append(E(src, surface=_flip_surface(src.surface), thickness=t,
                     material=mat))
    out += [E(x) for x in system.entries[i1 + 1:]]
    return _copy_system(system, out)

