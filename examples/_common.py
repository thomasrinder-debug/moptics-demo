"""Gemeinsame Hilfen der Beispiele: Pfade, Speichern, Anzeige."""

import os
import sys

import matplotlib

if "--show" not in sys.argv:
    matplotlib.use("Agg")

# Windows-Konsole: Umlaute und µ ausgeben können
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (ValueError, AttributeError):
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)


def out_path(name: str) -> str:
    return os.path.join(OUT, name + ".png")


def finish(fig, name: str) -> None:
    """Abbildung speichern; anzeigen nur mit --show."""
    import matplotlib.pyplot as plt

    fig.savefig(out_path(name), dpi=150, bbox_inches="tight")
    print(f"Bild gespeichert: {out_path(name)}")
    if __name__ != "__main__" and "--show" in sys.argv:
        plt.show()


def finish_3d(system, history, bundle, name: str, camera=None,
              embed: bool = False, **kwargs) -> str | None:
    """Drehbare 3D-Ansicht als examples/out/<name>_3d.html schreiben.

    ``kwargs`` gehen an ``figure_3d`` (color_by, lead_in, max_rays, title,
    ...); ``camera`` setzt die Blickrichtung beim Öffnen, z. B.
    ``dict(eye=dict(x=-1.0, y=-2.5, z=0.8))``. Ohne Plotly nur ein Hinweis.
    """
    try:
        from moptics.plotting3d import figure_3d, write_html_3d
        fig = figure_3d(system, history, bundle=bundle, **kwargs)
    except ImportError:
        print("3D-Ansicht übersprungen: Plotly fehlt "
              "(.venv\\Scripts\\python.exe -m pip install plotly)")
        return None
    if camera is not None:
        fig.update_layout(scene_camera=camera)
    path = os.path.join(OUT, name + "_3d.html")
    write_html_3d(fig, path, embed=embed)
    print(f"3D-Ansicht gespeichert: {path}")
    return path
