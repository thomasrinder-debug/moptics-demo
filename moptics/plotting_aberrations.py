"""Zeichnen der Bildfehler: Spotdiagramme, Querabweichungskurven,
Teilbilder des Querabweichungspolynoms, Farbfehler, Gaußstrahl."""

from __future__ import annotations

import numpy as np

from .plotting import plt, wavelength_to_rgb
from .aberrations import TERM_NAMES, aberration_polynomial


def _field_label(f, infinite):
    return f"{f:g}°" if infinite else f"{f:g} mm"


def plot_spot_diagram(sd, axs=None, center: str = "chief",
                      scale: float | None = None, size: float = 4.0,
                      airy: bool = True):
    """Spotdiagramme nebeneinander, ein Feld je Bild, Farbe je λ.

    ``center``: Bildmitte am Hauptstrahl (``"chief"``) oder am Schwerpunkt
    (``"centroid"``). ``scale``: halbe Bildbreite in µm (Vorgabe: größter
    Spot, gleich für alle Felder). Der Kreis zeigt das Beugungsscheibchen.
    """
    nf = len(sd.fields)
    if axs is None:
        fig, axs = plt.subplots(1, nf, figsize=(3.2 * nf, 3.4), squeeze=False)
        axs = axs[0]
    pts = []
    for i, b in enumerate(sd.bundles):
        q = b.p[b.alive, :2]
        c = sd.chief[i] if center == "chief" else q.mean(axis=0)
        pts.append((q - c) * 1e3)
    if scale is None:
        r = [np.max(np.abs(p)) for p in pts if len(p)]
        scale = 1.1 * max(r + [sd.airy_radius * 1e3 if airy else 0.0, 1e-3])
    for i, ax in enumerate(axs):
        b = sd.bundles[i]
        q = pts[i]
        ax.scatter(q[:, 0], q[:, 1], s=size, linewidths=0,
                   c=wavelength_to_rgb(b.wavelength[b.alive]))
        if airy and np.isfinite(sd.airy_radius):
            t = np.linspace(0, 2 * np.pi, 200)
            ra = sd.airy_radius * 1e3
            ax.plot(ra * np.cos(t), ra * np.sin(t), "k-", lw=0.8)
        ax.set_xlim(-scale, scale)
        ax.set_ylim(-scale, scale)
        ax.set_aspect("equal")
        ax.set_xlabel("x / µm")
        if i == 0:
            ax.set_ylabel("y / µm")
        ax.set_title(f"Feld {_field_label(sd.fields[i], sd.infinite)}\n"
                     f"RMS {sd.rms(i) * 1e3:.1f} µm", fontsize=9)
        ax.grid(True, lw=0.3)
    return axs


def plot_ray_fans(fan, axs=None, unit: float = 1e3):
    """Querabweichungskurven: oben meridional (Δy über p_y), unten
    sagittal (Δx über p_x), eine Spalte je Feld, Farbe je λ.
    ``unit``: Faktor für die Achse (1e3 → µm)."""
    nf = len(fan.fields)
    if axs is None:
        fig, axs = plt.subplots(2, nf, figsize=(3.2 * nf, 5.2),
                                squeeze=False, sharey=True)
    lab = "µm" if unit == 1e3 else "mm"
    for a in range(nf):
        for b, wl in enumerate(fan.wavelengths):
            col = wavelength_to_rgb(np.array([wl]))[0]
            axs[0][a].plot(fan.p, fan.ey[a, b] * unit, color=col,
                           label=f"{wl:.3f} µm")
            axs[1][a].plot(fan.p, fan.ex[a, b] * unit, color=col)
        axs[0][a].set_title(f"Feld {_field_label(fan.fields[a], fan.infinite)}",
                            fontsize=9)
        axs[0][a].set_xlabel("p_y")
        axs[1][a].set_xlabel("p_x")
        for r in (0, 1):
            axs[r][a].axhline(0, color="k", lw=0.5)
            axs[r][a].axvline(0, color="k", lw=0.5)
            axs[r][a].grid(True, lw=0.3)
    axs[0][0].set_ylabel(f"Δy / {lab} (meridional)")
    axs[1][0].set_ylabel(f"Δx / {lab} (sagittal)")
    if len(fan.wavelengths) > 1:
        axs[0][-1].legend(fontsize=7)
    return axs


def plot_aberration_terms(coeffs, h: float = 1.0, s_max: float = 1.0,
                          terms=("B1", "B2", "B3", "B4", "B5"), axs=None,
                          n_rings: int = 8, unit: float = 1e3,
                          total: bool = True):
    """Teilbilder: Spot jedes Terms allein und aller zusammen.

    Punkte der Pupille (hexapolar) bei Feld ``h`` (in den Einheiten der
    Koeffizienten, bei normierten Koeffizienten 1 = größtes Feld). Die
    Lage des idealen Bildpunkts (A2 h) ist abgezogen.
    """
    from .rays import pupil_points

    px, py = pupil_points(2.0 * s_max, n_rings, "hexapolar")
    s, th = np.hypot(px, py), np.arctan2(px, py)
    sel = list(terms) + (["alle"] if total else [])
    if axs is None:
        fig, axs = plt.subplots(1, len(sel), figsize=(2.6 * len(sel), 2.9))
    axs = np.atleast_1d(axs)
    data = []
    for t in sel:
        use = [x for x in terms] if t == "alle" else [t]
        x, y = aberration_polynomial(s, th, h, coeffs, use)
        data.append((x * unit, y * unit))
    lim = 1.1 * max(max(np.max(np.abs(x)), np.max(np.abs(y)))
                    for x, y in data) or 1.0
    for ax, t, (x, y) in zip(axs, sel, data):
        ax.scatter(x, y, s=4, c=s, cmap="viridis", linewidths=0)
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-lim, lim)
        ax.set_aspect("equal")
        ax.set_title(TERM_NAMES.get(t, "alle Terme"), fontsize=9)
        ax.grid(True, lw=0.3)
        ax.tick_params(labelsize=7)
    return axs


def plot_focal_shift(wavelengths, shift, ax=None, label=None, unit=1e3):
    """Farblängsfehler: Brennpunktverschiebung über λ (Vorgabe in µm)."""
    if ax is None:
        fig, ax = plt.subplots(figsize=(5, 3.5))
    ax.plot(np.asarray(shift) * unit, wavelengths, label=label)
    ax.axvline(0, color="k", lw=0.5)
    ax.set_xlabel("Brennpunktverschiebung / "
                  + ("µm" if unit == 1e3 else "mm"))
    ax.set_ylabel("λ / µm")
    ax.grid(True, lw=0.3)
    if label:
        ax.legend(fontsize=8)
    return ax


def plot_beam(path, ax=None, unit: float = 1.0, label=None, color=None):
    """Strahlradius ±w(z) eines Gaußstrahls; Flächen als senkrechte Linien.
    ``unit``: Faktor für w (1e3 → µm)."""
    if ax is None:
        fig, ax = plt.subplots(figsize=(8, 3))
    ln, = ax.plot(path.z, path.w * unit, color=color, label=label)
    ax.plot(path.z, -path.w * unit, color=ln.get_color())
    ax.fill_between(path.z, -path.w * unit, path.w * unit,
                    color=ln.get_color(), alpha=0.15)
    for z in path.z_surfaces:
        ax.axvline(z, color="0.6", lw=0.6)
    ax.set_xlabel("z / mm")
    ax.set_ylabel("w / " + ("µm" if unit == 1e3 else "mm"))
    ax.grid(True, lw=0.3)
    if label:
        ax.legend(fontsize=8)
    return ax
