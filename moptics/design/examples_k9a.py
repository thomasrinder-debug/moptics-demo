"""Beispiele zu Beugungsgitter und ABCD-Fläche (Kern K9a).

- :func:`transmission_grating`: Strichgitter aus dem RPHYL-Versuch O7
  (g = 1,764 µm, He-Ne 632,8 nm), dahinter eine dünne Linse f′ = 100 mm;
  die erste Ordnung läuft unter 21,0° und trifft die Brennebene bei
  f′·tan 21,0° ≈ 38,4 mm.
- :func:`littrow_grating`: Reflexionsgitter 1200 Linien/mm in Littrow-
  Aufstellung (2 sin θ = λT, θ = 22,31° bei 632,8 nm): Der Strahl der
  ersten Ordnung läuft in sich zurück. Ein Coordinate Break dreht das
  Gitter um −θ, ein zweiter dahinter um +θ zurück, so steht die
  Bildebene wieder senkrecht zur Achse (Strahl trifft sie bei y = 0).
- :func:`abcd_thin_lens`: dünne Linse aus der Tafelrechnung als ABCD-Fläche
  (1, 0, −1/f, 1) neben einer Paraxial-Fläche gleicher Brennweite; beide
  zusammen im Abstand 50 mm geben f′ = 66,67 mm wie zwei dünne Linsen.
"""

from __future__ import annotations

import math

from .document import (
    Cell, LensDocument, MarginalHeight, SurfaceRow, SystemData,
)

O7_PERIOD = 1.764          # µm, Gitterkonstante aus RPHYL O7
HENE = 0.6328              # µm


def transmission_grating() -> LensDocument:
    """Transmissionsgitter (RPHYL O7) mit Linse f′ = 100 mm dahinter."""
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="Blende", thickness=Cell(10.0),
                   is_stop=True),
        SurfaceRow("s2", kind="GRATING", comment="Gitter O7",
                   thickness=Cell(10.0),
                   lines_per_um=Cell(1.0 / O7_PERIOD),
                   grating_order=Cell(1.0), semi_diameter=6.0),
        SurfaceRow("s3", kind="PARAXIAL", comment="Linse f′ = 100 mm",
                   focal_length=Cell(100.0),
                   thickness=Cell(100.0), semi_diameter=12.0),
        SurfaceRow("s4", comment="Schirm"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=2.0,
                    fields=[(0.0, 1.0)], wavelengths=[(HENE, 1.0)],
                    primary=0, object_reference=10.0)
    return LensDocument("Transmissionsgitter (RPHYL O7)", sd, rows)


def littrow_angle(lines_per_um: float, wavelength: float,
                  order: float = 1.0) -> float:
    """Littrow-Winkel in Grad: 2 sin θ = M λ T."""
    return math.degrees(math.asin(0.5 * order * wavelength * lines_per_um))


def littrow_grating() -> LensDocument:
    """Reflexionsgitter 1200 Linien/mm in Littrow-Aufstellung."""
    t = 1.2
    theta = littrow_angle(t, HENE)
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", comment="Blende", thickness=Cell(50.0),
                   is_stop=True),
        SurfaceRow("s2", kind="COORDBRK", comment="Gitter drehen",
                   tilt_x=Cell(-theta)),
        SurfaceRow("s3", kind="GRATING", comment="Gitter 1200/mm",
                   glass=Cell("MIRROR"), thickness=Cell(0.0),
                   lines_per_um=Cell(t), grating_order=Cell(1.0)),
        SurfaceRow("s4", kind="COORDBRK", comment="zurückdrehen",
                   tilt_x=Cell(theta), thickness=Cell(-50.0)),
        SurfaceRow("s5", comment="zurück an der Blende"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=4.0,
                    fields=[(0.0, 1.0)], wavelengths=[(HENE, 1.0)],
                    primary=0, object_reference=10.0, afocal=True)
    return LensDocument("Littrow-Gitter 1200/mm", sd, rows)


def abcd_thin_lens() -> LensDocument:
    """ABCD-Fläche als dünne Linse neben einer Paraxial-Fläche."""
    f = 100.0
    rows = [
        SurfaceRow("s0", comment="Objekt", thickness=Cell(math.inf)),
        SurfaceRow("s1", kind="PARAXIAL", comment="Paraxial f′ = 100 mm",
                   focal_length=Cell(f), thickness=Cell(50.0),
                   is_stop=True),
        SurfaceRow("s2", kind="ABCD", comment="ABCD aus der Tafelrechnung",
                   abcd_cx=Cell(-1.0 / f), abcd_cy=Cell(-1.0 / f),
                   thickness=Cell(30.0, MarginalHeight(0.0))),
        SurfaceRow("s3", comment="Bild"),
    ]
    sd = SystemData(aperture_type="EPD", aperture_value=10.0,
                    fields=[(0.0, 1.0), (2.0, 1.0)],
                    wavelengths=[(0.5876, 1.0)], primary=0,
                    object_reference=10.0)
    return LensDocument("Dünne Linse als ABCD-Fläche", sd, rows)


EXAMPLES_K9A = {
    "Transmissionsgitter (O7)": transmission_grating,
    "Littrow-Gitter": littrow_grating,
    "ABCD-Fläche (dünne Linse)": abcd_thin_lens,
}

__all__ = ["EXAMPLES_K9A", "abcd_thin_lens", "littrow_angle",
           "littrow_grating", "transmission_grating"]
