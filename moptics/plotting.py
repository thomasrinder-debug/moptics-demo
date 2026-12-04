"""Zeichnen: Systemschnitt, 3D-Ansicht, Spotdiagramm, Dispersionskurven."""

from __future__ import annotations

import math

import matplotlib
import numpy as np

_INLINE = "module://matplotlib_inline.backend_inline"
if matplotlib.get_backend().lower() not in ("agg", _INLINE):
    try:
        matplotlib.use("Agg")
    except Exception:  # pragma: no cover
        pass

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402

from .materials import AIR, VACUUM  # noqa: E402
from .surfaces import (  # noqa: E402
    KIND_CONIC, KIND_CONIC_MIRROR, KIND_FLAT, KIND_MIRROR, KIND_PLANE,
    KIND_SPHERICAL, KIND_THIN_LENS,
)


def wavelength_to_rgb(wl_um) -> np.ndarray:
    """Einfache stückweise Näherung der Spektralfarbe (380–780 nm) als RGB in 0…1.

    Außerhalb des sichtbaren Bereichs grau. Vektorisiert über ``wl_um``.
    """
    wl = np.atleast_1d(np.asarray(wl_um, dtype=float)) * 1000.0
    r = np.zeros_like(wl)
    g = np.zeros_like(wl)
    b = np.zeros_like(wl)
    m = (wl >= 380) & (wl < 440)
    r[m] = -(wl[m] - 440) / 60.0
    b[m] = 1.0
    m = (wl >= 440) & (wl < 490)
    g[m] = (wl[m] - 440) / 50.0
    b[m] = 1.0
    m = (wl >= 490) & (wl < 510)
    g[m] = 1.0
    b[m] = -(wl[m] - 510) / 20.0
    m = (wl >= 510) & (wl < 580)
    r[m] = (wl[m] - 510) / 70.0
    g[m] = 1.0
    m = (wl >= 580) & (wl < 645)
    r[m] = 1.0
    g[m] = -(wl[m] - 645) / 65.0
    m = (wl >= 645) & (wl <= 780)
    r[m] = 1.0
    # Abschwächung an den Rändern
    fac = np.ones_like(wl)
    m = (wl >= 380) & (wl < 420)
    fac[m] = 0.3 + 0.7 * (wl[m] - 380) / 40.0
    m = (wl > 700) & (wl <= 780)
    fac[m] = 0.3 + 0.7 * (780 - wl[m]) / 80.0
    rgb = np.stack([r, g, b], axis=-1) * fac[:, None]
    rgb = rgb ** 0.8
    outside = (wl < 380) | (wl > 780)
    rgb[outside] = 0.5
    return rgb if np.ndim(wl_um) else rgb[0]


def _profile(surface, half: float, n: int = 64):
    """Profil (y, z) der Fläche über ±half."""
    y = np.linspace(-half, half, n)
    return y, surface.sag(np.abs(y))


def _max_half(system) -> float:
    halves = [e.surface.aperture.radius for e in system.entries if e.surface.aperture]
    return max(halves) if halves else 10.0


def _is_glass(material) -> bool:
    return material is not AIR and material is not VACUUM and \
        getattr(material, "name", "") not in ("AIR", "VACUUM")


def plot_layout(system, history=None, ax=None, plane: str = "yz",
                show_axes: bool = False,
                wavelengths=None, ray_alpha: float = 0.8, ray_width: float = 0.6,
                max_rays: int = 400):
    """2D-Schnitt des Systems mit optionalen Strahlen aus ``history``.

    ``plane``: "yz" (Standard) oder "xz". Strahlen in Wellenlängenfarbe;
    ``wavelengths`` (N,) dazu angeben, sonst eine Farbe.
    """
    if ax is None:
        fig, ax = plt.subplots(figsize=(9, 4))
    col = 1 if plane == "yz" else 0
    cs = system.compile()
    glob = cs.global_transforms()
    default_half = 0.5 * _max_half(system)
    profiles = []
    for i, e in enumerate(system.entries):
        s = e.surface
        G, g = glob[i]
        half = s.aperture.radius if s.aperture is not None else default_half
        k = s.kind
        if k in (KIND_SPHERICAL, KIND_CONIC, KIND_FLAT, KIND_MIRROR, KIND_CONIC_MIRROR):
            y, z = _profile(s, half)
            loc = np.zeros((3, len(y)))
            loc[col] = y
            loc[2] = z
            w = G @ loc + g[:, None]
            lw = 1.8 if s.reflective else 1.0
            ax.plot(w[2], w[col], color="k", lw=lw)
            profiles.append((i, w))
            if s.aperture is not None and s.aperture.kind == 2:  # Ringblende: Loch
                b = s.aperture.b
                yy = np.array([-b, b])
                loc = np.zeros((3, 2))
                loc[col] = yy
                loc[2] = s.sag(np.abs(yy))
                w2 = G @ loc + g[:, None]
                ax.plot(w2[2], w2[col], color="w", lw=lw + 1)
        elif k == KIND_THIN_LENS:
            loc = np.zeros((3, 2))
            loc[col] = [-half, half]
            w = G @ loc + g[:, None]
            ax.plot(w[2], w[col], color="k", lw=1.2)
            # Pfeile: Sammellinse nach außen, Zerstreuungslinse nach innen
            sgn = 1.0 if s.focal_length > 0 else -1.0
            ah = 0.08 * half
            for yy, sg in ((half, 1.0), (-half, -1.0)):
                base = yy - sg * sgn * ah
                ax.plot([w[2, 0] - ah * 0.6, w[2, 0], w[2, 0] + ah * 0.6],
                        [base, yy, base], color="k", lw=1.2)
        else:  # Ebene / Blende
            if s.aperture is not None:
                a = s.aperture.radius
                outer = a * 1.3 + 0.02 * default_half
                z0 = g[2]
                ax.plot([z0, z0], [a, outer], color="k", lw=2.5)
                ax.plot([z0, z0], [-a, -outer], color="k", lw=2.5)
                if s.aperture.kind == 2:
                    b = s.aperture.b
                    ax.plot([z0, z0], [-b, b], color="k", lw=2.5)
            else:
                ax.plot([g[2], g[2]], [-half, half], color="0.5", lw=0.8, ls="--")
        if show_axes:
            ax.annotate(s.name, (g[2], half * 1.05), fontsize=7, ha="center")
    # Glas einfärben
    for (i, w) in profiles:
        if i + 1 < len(system.entries) and _is_glass(system.entries[i].material):
            nxt = [q for q in profiles if q[0] == i + 1]
            if nxt:
                w2 = nxt[0][1]
                zz = np.concatenate([w[2], w2[2][::-1]])
                yy = np.concatenate([w[col], w2[col][::-1]])
                ax.fill(zz, yy, color="#9ec5e8", alpha=0.35, lw=0)
    # Strahlen
    if history is not None:
        hist = np.asarray(history)
        n_ray = hist.shape[1]
        step = max(1, n_ray // max_rays)
        idx = np.arange(0, n_ray, step)
        segs = [np.column_stack([hist[:, j, 2], hist[:, j, col]]) for j in idx]
        if wavelengths is not None:
            colors = wavelength_to_rgb(np.asarray(wavelengths)[idx])
        else:
            colors = "tab:red"
        ax.add_collection(LineCollection(segs, colors=colors, linewidths=ray_width,
                                         alpha=ray_alpha))
        ax.autoscale_view()
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_xlabel("z / mm")
    ax.set_ylabel(("y" if col == 1 else "x") + " / mm")
    ax.set_title(system.name)
    return ax


def plot_layout_3d(system, history=None, ax=None, wavelengths=None,
                   max_rays: int = 200):
    """3D-Ansicht: Aperturkreise/-ringe und Strahlen."""
    from mpl_toolkits.mplot3d.art3d import Line3DCollection

    if ax is None:
        fig = plt.figure(figsize=(8, 6))
        ax = fig.add_subplot(projection="3d")
    cs = system.compile()
    glob = cs.global_transforms()
    phi = np.linspace(0, 2 * np.pi, 65)
    default_half = 0.5 * _max_half(system)
    for i, e in enumerate(system.entries):
        s = e.surface
        G, g = glob[i]
        half = s.aperture.radius if s.aperture is not None else default_half
        radii = [half]
        if s.aperture is not None and s.aperture.kind == 2:
            radii.append(s.aperture.b)
        for a in radii:
            loc = np.vstack([a * np.cos(phi), a * np.sin(phi),
                             s.sag(np.full_like(phi, a))])
            w = G @ loc + g[:, None]
            ax.plot(w[2], w[0], w[1], color="k", lw=0.8)
    if history is not None:
        hist = np.asarray(history)
        n_ray = hist.shape[1]
        step = max(1, n_ray // max_rays)
        idx = np.arange(0, n_ray, step)
        segs = [np.column_stack([hist[:, j, 2], hist[:, j, 0], hist[:, j, 1]])
                for j in idx]
        colors = (wavelength_to_rgb(np.asarray(wavelengths)[idx])
                  if wavelengths is not None else "tab:red")
        ax.add_collection3d(Line3DCollection(segs, colors=colors, linewidths=0.5))
    ax.set_xlabel("z / mm")
    ax.set_ylabel("x / mm")
    ax.set_zlabel("y / mm")
    ax.set_title(system.name)
    try:
        ax.set_box_aspect(None, zoom=0.9)
    except TypeError:  # pragma: no cover
        pass
    return ax


def plot_spot(bundle, ax=None, color_by: str | None = "wavelength", equal: bool = True,
              size: float = 4.0, title: str | None = None):
    """Spotdiagramm der lebenden Strahlen mit RMS- und Max-Radius im Titel."""
    if ax is None:
        fig, ax = plt.subplots(figsize=(5, 5))
    m = bundle.alive
    x, y = bundle.p[m, 0], bundle.p[m, 1]
    if color_by == "wavelength":
        c = wavelength_to_rgb(bundle.wavelength[m])
    elif color_by == "field":
        c = bundle.field[m]
    else:
        c = "tab:blue"
    ax.scatter(x, y, s=size, c=c, linewidths=0)
    if equal:
        ax.set_aspect("equal")
    ax.set_xlabel("x / mm")
    ax.set_ylabel("y / mm")
    rms, rmax = bundle.rms_radius(), bundle.max_radius()
    t = title or "Spot"
    ax.set_title(f"{t}: RMS {rms * 1000:.2f} µm, max {rmax * 1000:.2f} µm "
                 f"({bundle.alive_count} Strahlen)")
    ax.grid(True, lw=0.3)
    return ax


def plot_dispersion(glass_list, wl_range=(0.4, 0.7), ax=None, n_points: int = 200):
    """n(λ) für mehrere Materialien."""
    if ax is None:
        fig, ax = plt.subplots(figsize=(6, 4))
    wl = np.linspace(wl_range[0], wl_range[1], n_points)
    for g in glass_list:
        ax.plot(wl, g(wl), label=g.name)
    ax.set_xlabel("λ / µm")
    ax.set_ylabel("n")
    ax.legend(fontsize=8)
    ax.grid(True, lw=0.3)
    return ax


def savefig(fig, path) -> None:
    """Abbildung speichern, Ordner anlegen."""
    import os

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path, dpi=150, bbox_inches="tight")
