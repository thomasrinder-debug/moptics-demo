"""Beispielsysteme als Dokumente (für Menü, Tests und Bildschirmfotos)."""

from __future__ import annotations

import math

from .aperture import circle
from .document import WL_C, WL_D, WL_F, Cell, LensDocument, MarginalHeight
from .document import Pickup, SurfaceRow, SurfaceTilt, SystemData
from .document import TiltDecenter

FDC = [(WL_F, 1.0), (WL_D, 1.0), (WL_C, 1.0)]


def achromat() -> LensDocument:
    """Achromat N-SK4 / LF5 (examples/achromat.py), Blende auf S1,
    Bildebene im paraxialen Fokus."""
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="S1", radius=Cell(237.9819),
                   thickness=Cell(25.0), glass=Cell("N-SK4"),
                   semi_diameter=10.0, is_stop=True),
        SurfaceRow("s2", comment="S2", radius=Cell(-52.9381),
                   thickness=Cell(1.82), semi_diameter=10.0),
        SurfaceRow("s3", comment="S3", radius=Cell(-50.3221),
                   thickness=Cell(2.5), glass=Cell("LF5"),
                   semi_diameter=10.0),
        SurfaceRow("s4", comment="S4", radius=Cell(-448.8330),
                   thickness=Cell(227.5897, MarginalHeight(0.0)),
                   semi_diameter=10.0),
        SurfaceRow("s5", comment="Bild"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=18.0,
                    fields=[(0.0, 1.0), (1.0, 1.0), (1.5, 1.0)],
                    wavelengths=list(FDC), primary=1,
                    object_reference=30.0)
    return LensDocument("Achromat N-SK4 / LF5", sd, rows)


# Bertele-Objektiv (US-Patent 2 721 499, Aviogon-Typ), Daten aus
# benchmark/bertele.py (C_020.zmx): Krümmung, Dicke, Glas, Halbdurchmesser.
_BERTELE = [
    (1.034746119489999900e-02, 5.654844, "PK1", 53.38327),
    (1.753521699449999900e-02, 16.807453, "", 44.179299),
    (4.949941884999999700e-03, 4.790909, "FK5", 43.720139),
    (2.288569413410000000e-02, 31.887037, "", 34.606915),
    (2.073197306299999800e-02, 28.745457, "LAK10", 28.267434),
    (4.665652542149999900e-02, 17.749927, "SK2", 16.306884),
    (-7.674011133399999900e-03, 2.591804, "", 12.445612),
    (0.0, 2.591804, "", 9.949856),                       # Blende
    (-2.857498647099999900e-03, 3.031625, "BALF5", 10.817625),
    (3.661275877660000200e-02, 23.876008, "SK14", 12.513033),
    (-3.012890315230000100e-02, 21.833981, "SF1", 18.090508),
    (-1.395046256110000000e-02, 36.285249, "", 26.462203),
    (-2.595399909809999900e-02, 14.765426, "LAKN6", 34.060178),
    (-1.048560583170000100e-02, 70.0, "", 50.397864),
]


def bertele() -> LensDocument:
    """Bertele-Weitwinkelobjektiv, Blende Fläche 8 (FLOAT), Felder bis 45°,
    Bildebene im paraxialen Fokus. Die Linsenflächen tragen Kreis-
    Flächenaperturen mit den Halbdurchmessern aus C_020.zmx (Fassungen);
    sie vignettieren die äußeren Felder (45°: 326 von 381 Strahlen). Der
    Halbdurchmesser allein beschneidet nicht (wie Zemax)."""
    rows = [SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf))]
    for i, (c, t, g, h) in enumerate(_BERTELE, start=1):
        r = math.inf if c == 0.0 else 1.0 / c
        row = SurfaceRow(f"s{i}", comment="Blende" if i == 8 else f"S{i}",
                         radius=Cell(r), thickness=Cell(t), glass=Cell(g),
                         semi_diameter=h, is_stop=(i == 8),
                         aperture=None if i == 8 else circle(h))
        rows.append(row)
    rows[-1].thickness = Cell(70.0, MarginalHeight(0.0))
    rows.append(SurfaceRow("s15", comment="Bild"))
    sd = SystemData(aperture_type="FLOAT", aperture_value=0.0,
                    fields=[(0.0, 1.0), (20.0, 1.0), (32.0, 1.0),
                            (40.0, 1.0), (45.0, 0.5)],
                    wavelengths=[(0.4861, 0.5), (0.5876, 1.0),
                                 (0.6563, 0.5)], primary=1,
                    ray_aiming="CHIEF", object_reference=20.0)
    return LensDocument("Bertele-Objektiv (US 2 721 499)", sd, rows)


def newton() -> LensDocument:
    """Newton-Teleskop 150 mm f/5: Parabolspiegel (Blende), 45°-Fangspiegel
    600 mm davor zwischen zwei Coordinate Breaks, Fokus 150 mm seitlich
    (Lösung M). Dicke hinter dem Hauptspiegel negativ, hinter dem
    Fangspiegel wieder positiv. Obstruktion durch den Fangspiegel ist hier
    nicht modelliert."""
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="Hauptspiegel", radius=Cell(-1500.0),
                   conic=Cell(-1.0), thickness=Cell(-600.0),
                   glass=Cell("MIRROR"), semi_diameter=76.0, is_stop=True),
        SurfaceRow("s2", kind="COORDBRK", comment="Faltung vor",
                   tilt_x=Cell(45.0)),
        SurfaceRow("s3", comment="Fangspiegel", glass=Cell("MIRROR"),
                   semi_diameter=32.0),
        SurfaceRow("s4", kind="COORDBRK", comment="Faltung nach",
                   tilt_x=Cell(45.0, Pickup("s2")),
                   thickness=Cell(150.0, MarginalHeight(0.0))),
        SurfaceRow("s5", comment="Bild"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=150.0,
                    fields=[(0.0, 1.0), (0.25, 1.0), (0.5, 1.0)],
                    object_reference=100.0)
    return LensDocument("Newton-Teleskop 150/750", sd, rows)


def fold_mirror() -> LensDocument:
    """Linse f′ ≈ 100 mm mit Planspiegel unter 45° (Ablenkung 90°) nach
    50 mm; gebaut mit dem Werkzeug „Faltspiegel einfügen“."""
    from . import lens_tools, templates
    doc = templates.lens_and_image()
    doc.title = "Linse mit Faltspiegel 90°"
    doc.set_solve("s2", "thickness", None)
    t = float(doc.row("s2").thickness.value)
    doc.set_value("s2", "thickness", 50.0)
    dummy = doc.insert_row(3, comment="Faltspiegel", thickness=t - 50.0,
                           semi_diameter=8.0)
    lens_tools.add_fold_mirror(doc, dummy, 90.0, "X")
    doc.set_solve(len(doc.rows) - 2, "thickness", MarginalHeight(0.0))
    doc.set_system(fields=[(0.0, 1.0), (2.0, 1.0)])
    doc.clear_history()
    return doc


def off_axis_parabola() -> LensDocument:
    """Off-axis-Parabolspiegel: Mutterparabel f′ = 500 mm, Bündel 50 mm
    Durchmesser 100 mm neben der Achse. Blende auf einer Hilfsfläche; der
    Spiegel ist im Reiter Tilt/Decenter um −100 mm in y dezentriert, das
    Bild liegt im Brennpunkt der Mutterparabel (Lösung M)."""
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="Eintrittspupille", thickness=Cell(200.0),
                   is_stop=True),
        SurfaceRow("s2", comment="OAP", radius=Cell(-1000.0),
                   conic=Cell(-1.0), glass=Cell("MIRROR"),
                   thickness=Cell(-500.0, MarginalHeight(0.0)),
                   tilt=SurfaceTilt(TiltDecenter(decenter_y=-100.0))),
        SurfaceRow("s3", comment="Bild"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=50.0,
                    fields=[(0.0, 1.0), (0.2, 1.0)], object_reference=50.0)
    return LensDocument("Off-axis-Parabolspiegel f′ = 500 mm", sd, rows)


#   Durchmesser, Radius (None = eben, "stop" = Blende), Dicke, Glas
_WEITWINKEL = (
    (347.98, 470.6696, 17.78, "K5"),
    (166.878, 86.96452, 68.8086, ""),
    (166.878, None, 15.24, "K5"),
    (114.3, 153.6471, 28.0162, ""),
    (102.87, -137.0178, 14.9606, "K5"),
    (105.4, -73.85812, 10.414, "SF1"),
    (105.41, -71.79056, 9.5758, "PK2"),
    (76.2, 56.05018, 15.494, ""),
    (78.74, None, 12.3952, "SF3"),
    (78.74, -129.9337, 13.1064, ""),
    (70.10411, 75.14082, 10.6426, "SSKN5"),
    (66.04, 95.15856, 19.05, ""),
    (57.404, 130.5662, 10.1346, "SF3"),
    (57.404, 228.3333, 16.1798, ""),
    (57.404, -190.4289, 11.6586, "SF5"),
    (57.404, -134.7343, 7.4168, ""),
    (31.92955, "stop", 8.9662, ""),
    (38.608, -103.3729, 5.1816, "SF8"),
    (51.308, 175.2905, 12.8016, "LAKN7"),
    (51.308, -96.92132, 0.508, ""),
    (55.88, 220.378, 15.9004, "LAKN7"),
    (55.88, -38.55212, 9.7028, "SF3"),
    (64.008, -150.8176, 0.6096, ""),
    (69.088, 62.24778, 12.8524, "LAKN7"),
    (69.088, 412.2471, 56.361, ""),
)


def weitwinkel() -> LensDocument:
    """Weitwinkelobjektiv mit 25 Flächen und 8 Schott-Gläsern aus der
    Matlab-Toolbox (dev/test210WideAngle.m, examples/weitwinkel.py),
    ohne die Verkippung um 105°. f′ ≈ 19,2 mm, Blendenzahl 2,0, Blende
    Fläche 17 (FLOAT). Felder bis 45°: Ab 40° gehen Strahlen durch
    Totalreflexion und verfehlte Flächen verloren (45°: 46 von 127),
    ab etwa 50° findet die Strahlzielung keinen Hauptstrahl mehr. Die
    Halbdurchmesser beschneiden nicht (wie Zemax); auch als
    Flächenapertur gesetzt ändern sie bis 48° nichts. Das Python-
    Original (Gitter über die ganze erste Fläche, ohne Strahlzielung)
    zeigt auch 60°; dafür braucht der Kern eine robustere Strahlzielung
    (``design/KERN_WUENSCHE.md``, Wunsch 22).
    Bildebene im paraxialen Fokus (Lösung M; Originaldicke 56,361 mm
    bei Objekt 1080 mm vor Fläche 1)."""
    rows = [SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf))]
    for i, (dia, r, t, g) in enumerate(_WEITWINKEL, start=1):
        stop = r == "stop"
        radius = math.inf if r is None or stop else r
        rows.append(SurfaceRow(
            f"s{i}", comment="Blende" if stop else f"S{i}",
            radius=Cell(radius), thickness=Cell(t), glass=Cell(g),
            semi_diameter=dia / 2, is_stop=stop))
    rows[-1].thickness = Cell(56.361, MarginalHeight(0.0))
    rows.append(SurfaceRow(f"s{len(rows)}", comment="Bild"))
    sd = SystemData(aperture_type="FLOAT", aperture_value=0.0,
                    fields=[(0.0, 1.0), (15.0, 1.0), (30.0, 1.0),
                            (45.0, 1.0)],
                    wavelengths=[(0.5468, 1.0)],
                    ray_aiming="CHIEF", object_reference=20.0)
    return LensDocument("Weitwinkelobjektiv (25 Flächen)", sd, rows)


EXAMPLES = {"Achromat": achromat, "Bertele-Objektiv": bertele,
            "Weitwinkelobjektiv": weitwinkel,
            "Newton-Teleskop": newton, "Faltspiegel 90°": fold_mirror,
            "Off-axis-Parabolspiegel": off_axis_parabola}
# Gitter und ABCD-Fläche (Kern K9a)
from .examples_k9a import EXAMPLES_K9A  # noqa: E402

EXAMPLES.update(EXAMPLES_K9A)
# Demo: höchstens 6 Flächen; Bertele (14) und Weitwinkel (25) fehlen
for _k in ("Bertele-Objektiv", "Weitwinkelobjektiv"):
    EXAMPLES.pop(_k)
