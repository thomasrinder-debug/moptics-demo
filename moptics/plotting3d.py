"""Drehbare 3D-Ansicht eines optischen Systems mit Plotly.

``figure_3d(system, history, bundle=...)`` baut eine Plotly-Figur:
Flächen als Netze über ihre Apertur (Kugel, Kegelschnitt, Planfläche,
Spiegel), Linsenkörper zwischen zwei Glasflächen nach Glas eingefärbt,
Blenden als Ringe, dünne Linsen und Ebenen als Scheiben, Strahlen aus der
Trace-History. Verkippte und gefaltete Systeme werden über die globalen
Transformationen des kompilierten Systems richtig gezeichnet.

Plotly ist eine optionale Abhängigkeit (``pip install plotly``) und wird
erst beim Aufruf importiert. ``write_html_3d`` speichert die Figur als
HTML-Datei, die sich im Browser drehen lässt und in Moodle einbinden lässt.

Achsen der Figur: Plotly-x = optische Achse z, Plotly-y = x, Plotly-z = y.
"""

from __future__ import annotations

import numpy as np

from .plotting import _is_glass, wavelength_to_rgb
from .surfaces import (
    AP_ANNULAR, AP_RECT, KIND_CONIC_MIRROR, KIND_MIRROR, KIND_PLANE,
    KIND_THIN_LENS,
)

# Vorgaben für die Darstellung
N_RHO = 14          # radiale Stützstellen je Fläche
N_PHI = 48          # Stützstellen im Umfang
FIELD_COLORS = ("#d62728", "#ff7f0e", "#2ca02c", "#1f77b4", "#9467bd",
                "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf")
GLASS_PALETTE = ("#a6cee3", "#b2df8a", "#fb9a99", "#fdbf6f", "#cab2d6",
                 "#ffff99", "#e31a1c", "#1f78b4", "#33a02c", "#ff7f00")
MIRROR_COLOR = "#b0b0b0"
STOP_COLOR = "#222222"
PLANE_COLOR = "#888888"
THIN_LENS_COLOR = "#7fb3d5"


def _plotly():
    try:
        import plotly.graph_objects as go
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "plotting3d braucht Plotly: .venv\\Scripts\\python.exe -m pip install plotly"
        ) from exc
    return go


def _to_global(G, g, x, y, z):
    """Lokale Punkte (Arrays) ins globale System; liefert (X, Y, Z) flach."""
    loc = np.vstack([np.ravel(x), np.ravel(y), np.ravel(z)])
    w = G @ loc + np.asarray(g)[:, None]
    return w[0], w[1], w[2]


def _grid_triangles(n_rows: int, n_cols: int, periodic: bool):
    """Dreiecksindizes eines (n_rows × n_cols)-Gitters, wahlweise periodisch."""
    i, j, k = [], [], []
    cols = n_cols if periodic else n_cols - 1
    for a in range(n_rows - 1):
        for b in range(cols):
            b2 = (b + 1) % n_cols
            p00 = a * n_cols + b
            p01 = a * n_cols + b2
            p10 = (a + 1) * n_cols + b
            p11 = (a + 1) * n_cols + b2
            i += [p00, p00]
            j += [p10, p11]
            k += [p11, p01]
    return i, j, k


def _mesh(go, G, g, x, y, z, i, j, k, color, name, opacity, hover=True):
    X, Y, Z = _to_global(G, g, x, y, z)
    return go.Mesh3d(x=Z, y=X, z=Y, i=i, j=j, k=k, color=color, opacity=opacity,
                     name=name, hovertext=name,
                     hoverinfo="text" if hover else "skip",
                     lighting=dict(ambient=0.6, diffuse=0.6, specular=0.2),
                     showlegend=False)


def _rot_surface_mesh(go, surface, G, g, r_in, r_out, color, name, opacity):
    """Rotationsfläche z = sag(rho) für r_in ≤ rho ≤ r_out."""
    rho = np.linspace(r_in, r_out, N_RHO)
    phi = np.linspace(0.0, 2.0 * np.pi, N_PHI, endpoint=False)
    P, R = np.meshgrid(phi, rho)
    x, y = R * np.cos(P), R * np.sin(P)
    z = surface.sag(R)
    i, j, k = _grid_triangles(N_RHO, N_PHI, periodic=True)
    return _mesh(go, G, g, x, y, z, i, j, k, color, name, opacity)


def _rect_surface_mesh(go, surface, G, g, half_w, half_h, color, name, opacity):
    """Fläche über einer Rechteckapertur (sag_grid)."""
    xs = np.linspace(-half_w, half_w, N_RHO)
    ys = np.linspace(-half_h, half_h, N_RHO)
    X, Y = np.meshgrid(xs, ys)
    z = surface.sag_grid(X, Y)
    i, j, k = _grid_triangles(N_RHO, N_RHO, periodic=False)
    return _mesh(go, G, g, X, Y, z, i, j, k, color, name, opacity)


def _ring_mesh(go, G, g, r_in, r_out, color, name, opacity, z0=0.0):
    """Flacher Ring in der lokalen Ebene z = z0 (Blende, Scheibe mit r_in = 0)."""
    phi = np.linspace(0.0, 2.0 * np.pi, N_PHI, endpoint=False)
    x = np.concatenate([r_out * np.cos(phi), r_in * np.cos(phi)])
    y = np.concatenate([r_out * np.sin(phi), r_in * np.sin(phi)])
    z = np.full_like(x, z0)
    i, j, k = _grid_triangles(2, N_PHI, periodic=True)
    return _mesh(go, G, g, x, y, z, i, j, k, color, name, opacity)


def _rim_points(surface, G, g, r):
    """Randkurve der Fläche beim Radius r in globalen Koordinaten (3, N_PHI)."""
    phi = np.linspace(0.0, 2.0 * np.pi, N_PHI, endpoint=False)
    x, y = r * np.cos(phi), r * np.sin(phi)
    z = surface.sag(np.full_like(phi, r)) if surface.kind != KIND_PLANE \
        else np.zeros_like(phi)
    X, Y, Z = _to_global(G, g, x, y, z)
    return np.vstack([X, Y, Z])


def _edge_mesh(go, rim_a, rim_b, color, name):
    """Mantel zwischen zwei Randkurven (Linsenkörper)."""
    pts = np.hstack([rim_a, rim_b])
    i, j, k = _grid_triangles(2, N_PHI, periodic=True)
    return go.Mesh3d(x=pts[2], y=pts[0], z=pts[1], i=i, j=j, k=k, color=color,
                     opacity=0.35, name=name, hoverinfo="skip", showlegend=False)


def _ray_trace(go, hist, color, name, width=1.5, opacity=0.7):
    """Strahlsegmente einer Gruppe als eine Linienspur (None trennt Strahlen)."""
    xs, ys, zs = [], [], []
    for r in range(hist.shape[1]):
        seg = hist[:, r, :]
        ok = np.isfinite(seg[:, 0])
        if ok.sum() < 2:
            continue
        seg = seg[ok]
        xs += list(seg[:, 2]) + [None]
        ys += list(seg[:, 0]) + [None]
        zs += list(seg[:, 1]) + [None]
    return go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", name=name,
                        line=dict(color=color, width=width), opacity=opacity,
                        hoverinfo="name")


def _css_rgb(rgb) -> str:
    r, g, b = (int(round(255 * float(c))) for c in rgb[:3])
    return f"rgb({r},{g},{b})"


def figure_3d(system, history=None, bundle=None, color_by: str = "field",
              colors=None, lead_in: float = 0.0, max_rays: int = 300,
              image_radius: float | None = None, show_bodies: bool = True,
              title: str | None = None, field_labels=None):
    """Plotly-Figur des Systems mit optionalen Strahlen.

    ``history``: Trace-History (n_surfaces, N, 3) in globalen Koordinaten aus
    ``system.trace(bundle, keep_history=True)``. ``bundle``: das Eingangsbündel,
    nötig für ``color_by="field"``/``"wavelength"`` und für ``lead_in`` (Vorlauf
    in mm vor der ersten Fläche, nur zum Zeichnen). ``color_by``: "field",
    "wavelength" oder None (eine Farbe). ``colors``: eigene Farbliste bzw. eine
    Farbe. ``image_radius``: Radius der gezeichneten Bildebene (Vorgabe: ihre
    Apertur, sonst halbe größte Apertur). ``field_labels``: Beschriftung je
    Feldnummer für die Legende (Liste oder dict, z. B. ``["0°", "20°"]``).
    Rückgabe: ``plotly.graph_objects.Figure``.
    """
    go = _plotly()
    cs = system.compile()
    glob = cs.global_transforms()
    entries = system.entries
    n = len(entries)
    halves = [e.surface.aperture.radius for e in entries if e.surface.aperture]
    default_half = 0.5 * (max(halves) if halves else 10.0)
    glass_color: dict[str, str] = {}
    traces = []

    for idx, e in enumerate(entries):
        s = e.surface
        G, g = glob[idx]
        ap = s.aperture
        r_out = ap.radius if ap is not None else default_half
        r_in = ap.b if (ap is not None and ap.kind == AP_ANNULAR) else 0.0
        mat_after = e.material if _is_glass(e.material) else None
        mat_before = (entries[idx - 1].material
                      if idx > 0 and _is_glass(entries[idx - 1].material) else None)
        glass = mat_after or mat_before
        if glass is not None and glass.name not in glass_color:
            glass_color[glass.name] = GLASS_PALETTE[len(glass_color) % len(GLASS_PALETTE)]

        if s.kind == KIND_PLANE:
            if idx == n - 1:
                r = image_radius if image_radius is not None else \
                    (ap.radius if ap is not None else default_half)
                traces.append(_ring_mesh(go, G, g, 0.0, r, PLANE_COLOR,
                                         f"{s.name} (Bildebene)", 0.25))
            elif ap is not None:
                traces.append(_ring_mesh(go, G, g, r_out, 1.25 * r_out, STOP_COLOR,
                                         f"{s.name} (Ø {2 * r_out:.2f} mm)", 0.8))
                if r_in > 0.0:
                    traces.append(_ring_mesh(go, G, g, 0.0, r_in, STOP_COLOR,
                                             f"{s.name} Obstruktion", 0.8))
            else:
                traces.append(_ring_mesh(go, G, g, 0.0, default_half, PLANE_COLOR,
                                         s.name, 0.15))
            continue

        if s.kind == KIND_THIN_LENS:
            traces.append(_ring_mesh(go, G, g, r_in, r_out, THIN_LENS_COLOR,
                                     f"{s.name}: f = {s.focal_length:.2f} mm", 0.5))
            continue

        reflective = s.kind in (KIND_MIRROR, KIND_CONIC_MIRROR)
        color = MIRROR_COLOR if reflective else glass_color.get(
            glass.name if glass else "", "#cccccc")
        opacity = 0.9 if reflective else 0.55
        label = s.name
        radius = getattr(s, "radius", None)
        if radius is not None and np.isfinite(radius):
            label += f": r = {radius:.3f} mm"
        conic = getattr(s, "conic", None)
        if conic:
            label += f", K = {conic:.4f}"
        label += f", Ø {2 * r_out:.2f} mm"
        if mat_after is not None:
            label += f", dahinter {mat_after.name}"
        if ap is not None and ap.kind == AP_RECT:
            traces.append(_rect_surface_mesh(go, s, G, g, ap.a, ap.b, color, label,
                                             opacity))
        else:
            traces.append(_rot_surface_mesh(go, s, G, g, r_in, r_out, color, label,
                                            opacity))

        # Linsenkörper: Mantel zum Rand der nächsten Fläche, wenn Glas folgt
        if show_bodies and mat_after is not None and idx + 1 < n:
            s2 = entries[idx + 1].surface
            G2, g2 = glob[idx + 1]
            r_edge = min(r_out, s2.aperture.radius if s2.aperture else r_out)
            traces.append(_edge_mesh(go, _rim_points(s, G, g, r_edge),
                                     _rim_points(s2, G2, g2, r_edge),
                                     color, mat_after.name))

    if history is not None:
        hist = np.asarray(history, dtype=float)
        n_ray = hist.shape[1]
        if bundle is not None and lead_in > 0.0:
            lead = (bundle.p - lead_in * bundle.d)[None, :, :]
            hist = np.concatenate([lead, hist], axis=0)
        step = max(1, n_ray // max_rays)
        idx = np.arange(0, n_ray, step)
        hist = hist[:, idx, :]
        if color_by == "field" and bundle is not None:
            fields = np.asarray(bundle.field)[idx]
            for k_f, f in enumerate(np.unique(fields)):
                m = fields == f
                col = (colors[k_f % len(colors)] if colors
                       else FIELD_COLORS[k_f % len(FIELD_COLORS)])
                try:
                    label = f"Feld {field_labels[int(f)]}"
                except (TypeError, KeyError, IndexError):
                    label = f"Feld {int(f)}"
                traces.append(_ray_trace(go, hist[:, m, :], col,
                                         f"{label} ({m.sum()} Strahlen)"))
        elif color_by == "wavelength" and bundle is not None:
            wls = np.asarray(bundle.wavelength)[idx]
            for wl in np.unique(wls):
                m = wls == wl
                col = _css_rgb(wavelength_to_rgb(np.array([wl]))[0])
                traces.append(_ray_trace(go, hist[:, m, :], col,
                                         f"λ = {wl:.4f} µm ({m.sum()} Strahlen)"))
        else:
            col = colors if isinstance(colors, str) else "#d62728"
            traces.append(_ray_trace(go, hist, col, f"Strahlen ({len(idx)})"))

    fig = go.Figure(data=traces)
    fig.update_layout(
        title=title if title is not None else system.name,
        scene=dict(xaxis_title="z / mm", yaxis_title="x / mm",
                   zaxis_title="y / mm", aspectmode="data",
                   camera=dict(eye=dict(x=-1.1, y=-1.9, z=0.6))),
        legend=dict(itemsizing="constant"), margin=dict(l=0, r=0, t=50, b=0))
    return fig


def write_html_3d(fig, path: str, embed: bool = False) -> str:
    """Figur als HTML speichern. ``embed=True`` bettet Plotly ein (ca. 4 MB,
    läuft ohne Internet); sonst wird Plotly vom CDN geladen."""
    import os
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.write_html(path, include_plotlyjs=True if embed else "cdn",
                   default_height="95vh")
    return path
