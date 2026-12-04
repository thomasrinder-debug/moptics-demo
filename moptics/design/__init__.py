"""Dokumentmodell des moptics Designer, ohne Qt.

Ablauf::

    from moptics.design import templates, build, fileio
    doc = templates.lens_and_image()
    doc.set_value(1, "radius", 80)        # Befehl, rückgängig mit doc.undo()
    model = build(doc)                    # neues System, Kenngrößen im Kern
    model.characteristics.f_prime
    fileio.save(doc, "linse.mdesign")

Konzept und Spezifikation: ``GUI_KONZEPT.md`` (Teil B.1, B.2, B.6).
"""

from .build import Characteristics, DesignModel, build, build_system
from .document import (
    Cell, Command, EdgeThickness, FNumber, LensDocument, MarginalHeight,
    Pickup, SurfaceRow, SurfaceTilt, SystemData, TiltDecenter, Variable,
)
from .fileio import load, save
from .solve import Issue, Resolved, find_glass, resolve

__all__ = [
    "Cell", "Characteristics", "Command", "DesignModel", "EdgeThickness",
    "FNumber", "Issue",
    "LensDocument", "MarginalHeight", "Pickup", "Resolved", "SurfaceRow",
    "SurfaceTilt", "SystemData", "TiltDecenter", "Variable", "build", "build_system", "find_glass", "load",
    "resolve", "save",
]
