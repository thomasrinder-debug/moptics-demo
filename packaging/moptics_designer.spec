# PyInstaller-Spezifikation des moptics Designers (onedir).
# Aufruf über build_release.ps1; braucht die Umgebungsvariablen
#   MOPTICS_SRC        Quellbaum (Export) mit moptics/ und gebautem _kern.pyd
#   MOPTICS_PACKAGING  dieser Ordner (Startdatei, Rauchtest, Symbol)
# -*- mode: python ; coding: utf-8 -*-

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

SRC = Path(os.environ["MOPTICS_SRC"])
PKG = Path(os.environ["MOPTICS_PACKAGING"])
MOPTICS = SRC / "moptics"

# Datendateien des Pakets: Glaskataloge, Texte (TOML), Übersetzung (.qm)
datas = []
for pattern in ("data/glass/*.agf", "design/data/*.toml",
                "design/data/i18n/*.toml", "gui/uebersetzung/*.qm"):
    for f in MOPTICS.glob(pattern):
        datas.append((str(f), str(Path("moptics") / f.parent.relative_to(MOPTICS))))

# Lizenztexte der mitgelieferten Bibliotheken (LGPL für Qt for Python)
import sys as _sys
_sys.path.insert(0, str(PKG))
from lizenzen_dritter import sammeln
_liz = sammeln(Path(os.environ.get("MOPTICS_BUILD_TMP", PKG / "build")) / "Lizenzen")
for f in _liz.rglob("*"):
    if f.is_file():
        datas.append((str(f), str(Path("Lizenzen") / f.parent.relative_to(_liz))))

# Lizenz der Demo (nur im Export mit Profil demo vorhanden)
if (SRC / "LICENSE.txt").is_file():
    datas.append((str(SRC / "LICENSE.txt"), "."))

# moptics lädt einige Module erst bei Bedarf (Assistent, Optimierung, …)
hiddenimports = collect_submodules(
    "moptics", filter=lambda n: ".tests" not in n)
hiddenimports += ["moptics._kern", "rauchtest"]

# Nicht gebraucht: andere Qt-Bindungen, Tk, Test- und Notebook-Werkzeuge,
# Plotly (nur HTML-Export, optional), VTK-Teile für Web, VR und Video.
excludes = [
    "tkinter", "_tkinter", "PyQt5", "PyQt6", "PySide2",
    "IPython", "jupyter", "notebook", "pytest", "sphinx",
    "plotly", "trame", "trame_vtk", "trame_vtk3d",
    "matplotlib.backends.backend_tkagg", "matplotlib.backends.backend_gtk3agg",
    "matplotlib.backends.backend_wx", "matplotlib.backends.backend_wxagg",
    "vtkmodules.web", "vtkmodules.tk", "vtkmodules.gtk", "vtkmodules.wx",
    "vtkmodules.test", "vtkmodules.vtkRenderingVR",
    "vtkmodules.vtkRenderingVRModels", "vtkmodules.vtkWebCore",
    "vtkmodules.vtkWebGLExporter", "vtkmodules.vtkIOMovie",
    "vtkmodules.vtkIOOggTheora", "vtkmodules.vtkIOVideo",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
    "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtPdf",
    "PySide6.Qt3DCore", "PySide6.QtMultimedia",
]

# VTK verschlanken. Die 3D-Ansicht zeichnet Flächen und Strahlen mit
# Plotter, PolyData und StructuredGrid; gebraucht werden Common, Filters,
# Imaging, Rendering, Interaction und wenige IO-Module (Bild, Legacy, XML).
# Ohne die Familien unten fallen ihre Bibliotheken in vtk.libs weg
# (viskores/VTK-m allein rund 40 MB). Ob alles Übrige zusammenpasst, prüft
# der Rauchtest („VTK-Module importierbar“).
import fnmatch
import vtkmodules

VTK_KEEP_IO = {"vtkIOCore", "vtkIOImage", "vtkIOLegacy", "vtkIOXML",
               "vtkIOXMLParser", "vtkIOGeometry", "vtkIOPLY",
               "vtkIOCellGrid"}       # IOLegacy braucht IOCellGrid
VTK_DROP = [
    "vtkAcceleratorsVTKm*",                 # VTK-m / viskores
    "vtkIO*",                               # Dateiformate (außer VTK_KEEP_IO)
    "vtkDomainsChemistry*", "vtkGeovis*", "vtkInfovis*", "vtkViewsInfovis",
    "vtkRenderingOpenXR*", "vtkRenderingWebXR", "vtkRenderingVR*",
    "vtkRenderingVtkJS", "vtkRenderingParallel", "vtkFiltersParallel*",
    "vtkRenderingVolumeAMR", "vtkFiltersAMR", "vtkRenderingLICOpenGL2",
    "vtkRenderingCellGrid",
    "vtkSerializationManager", "vtkTesting*", "vtkWeb*",
]
for _f in os.listdir(os.path.dirname(vtkmodules.__file__)):
    _name = _f.split(".")[0]
    if (_f.endswith(".pyd") and _name not in VTK_KEEP_IO
            and any(fnmatch.fnmatch(_name, p) for p in VTK_DROP)):
        excludes.append("vtkmodules." + _name)

a = Analysis(
    [str(PKG / "moptics_designer.py")],
    pathex=[str(SRC), str(PKG)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={
        # matplotlib: nur das Qt-Backend der Oberfläche und Agg
        "matplotlib": {"backends": ["QtAgg", "Agg"]},
    },
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

icon = PKG / "moptics.ico"
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="moptics-designer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(icon) if icon.exists() else None,
    version=os.environ.get("MOPTICS_VERSION_FILE") or None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="moptics-designer",
)
