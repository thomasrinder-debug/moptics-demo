"""Gaußstrahl: Taille, Rayleigh-Länge, Divergenz, Fokussierung.

Längen in mm, Wellenlänge in µm (wie im übrigen Paket), Strahlradius w
ist der 1/e²-Radius der Intensität. Formeln für einen Strahl in einem
Medium mit Brechzahl n:

    z_R = π w0² n / λ            Rayleigh-Länge
    θ   = λ / (π n w0)           halber Divergenzwinkel (Fernfeld)
    w(z) = w0 √(1 + (z/z_R)²)
    R(z) = z (1 + (z_R/z)²)      Krümmungsradius der Wellenfront

Durch Linsen und Strecken läuft der Strahl über den komplexen
Strahlparameter q = z + i z_R mit denselben ABCD-Matrizen wie die
Paraxialrechnung: q' = (A q + B)/(C q + D). Nach außen genügen Taille und
Rayleigh-Länge; q bleibt intern.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .paraxial import _index_table, surface_matrix


@dataclass
class GaussBeam:
    """Gaußstrahl mit Taillenradius ``w0`` (mm) an der Stelle ``z_waist``."""

    w0: float
    wavelength: float = 0.6328
    z_waist: float = 0.0
    n: float = 1.0

    @property
    def lam(self) -> float:
        """Wellenlänge im Vakuum in mm."""
        return self.wavelength * 1e-3

    @property
    def z_r(self) -> float:
        """Rayleigh-Länge in mm."""
        return math.pi * self.w0**2 * self.n / self.lam

    @property
    def divergence(self) -> float:
        """Halber Divergenzwinkel im Fernfeld in rad."""
        return self.lam / (math.pi * self.n * self.w0)

    def w(self, z):
        """Strahlradius an der Stelle z (mm)."""
        dz = np.asarray(z, dtype=float) - self.z_waist
        return self.w0 * np.sqrt(1.0 + (dz / self.z_r) ** 2)

    def radius_of_curvature(self, z):
        """Krümmungsradius der Wellenfront (inf in der Taille)."""
        dz = np.asarray(z, dtype=float) - self.z_waist
        with np.errstate(divide="ignore"):
            return np.where(dz == 0, np.inf, dz * (1 + (self.z_r / dz) ** 2))

    def q(self, z: float) -> complex:
        return complex(z - self.z_waist, self.z_r)

    @classmethod
    def from_q(cls, q: complex, z: float, wavelength: float,
               n: float = 1.0) -> "GaussBeam":
        """Strahl aus dem Parameter q an der Stelle z."""
        z_r = q.imag
        w0 = math.sqrt(z_r * wavelength * 1e-3 / (math.pi * n))
        return cls(w0, wavelength, z - q.real, n)

    def __str__(self) -> str:
        return (f"Gaußstrahl λ = {self.wavelength:.4f} µm: "
                f"w0 = {self.w0 * 1e3:.2f} µm bei z = {self.z_waist:.3f} mm,"
                f" z_R = {self.z_r:.3f} mm, "
                f"θ = {self.divergence * 1e3:.3f} mrad")


def apply_matrix(beam: GaussBeam, M, z: float, n_out: float | None = None
                 ) -> GaussBeam:
    """Strahl durch ein Element mit (y, u)-Matrix M an der Stelle z."""
    A, B, C, D = np.asarray(M, dtype=float).ravel()
    q1 = beam.q(z)
    q2 = (A * q1 + B) / (C * q1 + D)
    return GaussBeam.from_q(q2, z, beam.wavelength,
                            beam.n if n_out is None else n_out)


def thin_lens(beam: GaussBeam, f: float, z: float) -> GaussBeam:
    """Strahl hinter einer dünnen Linse mit Brennweite f an der Stelle z."""
    return apply_matrix(beam, [[1.0, 0.0], [-1.0 / f, 1.0]], z)


def focus_radius(w_lens: float, f: float, wavelength: float = 0.6328
                 ) -> float:
    """Näherung für den Taillenradius im Fokus: w0' ≈ λ f/(π w_Linse).

    Gilt, wenn die Taille vor der Linse weit entfernt oder an der Linse
    liegt und f klein gegen die Rayleigh-Länge des einfallenden Strahls ist.
    """
    return wavelength * 1e-3 * f / (math.pi * w_lens)


@dataclass
class BeamPath:
    """Strahlradius längs der Achse durch ein System."""

    z: np.ndarray
    w: np.ndarray
    beams: list           # Strahl in jedem Abschnitt (hinter Fläche i)
    z_surfaces: np.ndarray


def propagate(system, beam: GaussBeam, z_end: float | None = None,
              n_points: int = 200) -> BeamPath:
    """Gaußstrahl durch ein zentriertes System verfolgen.

    ``beam`` ist vor Fläche 0 gegeben (Koordinaten wie die Strahlen,
    z = 0 am Scheitel der Fläche 0). Verwendet die paraxialen Matrizen der
    Flächen (Brechzahlen bei ``beam.wavelength``). ``z_end``: Ende der
    Darstellung (Vorgabe: letzte Fläche).
    """
    z_s = system.surface_z()
    n_tab = _index_table(system, beam.wavelength)
    if z_end is None:
        z_end = float(z_s[-1])
    zs, ws, beams = [], [], []
    cur = GaussBeam(beam.w0, beam.wavelength, beam.z_waist, n_tab[0])
    z_prev = min(float(z_s[0]), beam.z_waist)
    for i, e in enumerate(system.entries):
        seg = np.linspace(z_prev, z_s[i], n_points // max(1, len(z_s)) + 2)
        zs.append(seg)
        ws.append(cur.w(seg))
        M = surface_matrix(system, i, beam.wavelength)
        cur = apply_matrix(cur, M, float(z_s[i]), n_tab[i + 1])
        beams.append(cur)
        z_prev = float(z_s[i])
    if z_end > z_prev:
        seg = np.linspace(z_prev, z_end, n_points // 2)
        zs.append(seg)
        ws.append(cur.w(seg))
    return BeamPath(np.concatenate(zs), np.concatenate(ws), beams, z_s)


def beam_expander(beam: GaussBeam, f1: float, f2: float, z1: float
                  ) -> GaussBeam:
    """Kepler-Aufweiter: Linse f1 bei z1, Linse f2 im Abstand f1 + f2."""
    b = thin_lens(beam, f1, z1)
    return thin_lens(b, f2, z1 + f1 + f2)


__all__ = ["GaussBeam", "apply_matrix", "thin_lens", "focus_radius",
           "propagate", "BeamPath", "beam_expander"]
