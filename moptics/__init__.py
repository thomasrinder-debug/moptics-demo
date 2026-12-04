"""moptics: sequentielle Strahldurchrechnung für die Lehre.

Python-Portierung der Matlab-Toolbox MOptics (Thomas Rinder, HAW Kiel).
Längen in mm, Wellenlängen in µm. Öffentliche API siehe README.
"""

from .aberrations import (
    AberrationCoefficients, RayFan, SpotDiagram, aberration_polynomial,
    achromat_powers, fit_aberrations, focal_shift, lateral_color, lens_radii,
    ray_fans, spot_diagram,
)
from .analysis import (
    FocusResult, Merit, longitudinal_chromatic, merit_rms_spot, quick_focus,
    spot_matrix, spot_vs_wavelength, transverse_ray_fan,
)
from .compiled import CompiledSystem, Workspace, rms_spot_radius, trace_compiled
from .din import (
    DinCardinal, cardinal_points_din, din_cardinal, din_refraction,
    din_thin_lens, din_transfer, from_din, system_matrix_din, to_din,
)
from .gauss import GaussBeam, beam_expander, focus_radius, propagate
from .materials import (
    AIR, VACUUM, ConstantIndex, Glass, GlassCatalog, Material, available_catalogs,
    parse_agf,
)
from .paraxial import (
    CardinalPoints, cardinal_points, efl_compiled, image_distance, magnification,
    mirror, paraxial_trace, refraction, system_matrix, system_matrix_compiled,
    thin_lens, transfer,
)
from .plotting import (
    plot_dispersion, plot_layout, plot_layout_3d, plot_spot, savefig, wavelength_to_rgb,
)
from .plotting_aberrations import (
    plot_aberration_terms, plot_beam, plot_focal_shift, plot_ray_fans,
    plot_spot_diagram,
)
from .plotting3d import figure_3d, write_html_3d
from .pupils import (
    Pupils, aperture_data, find_aperture_stop, paraxial_rays, pupils,
    ray_through_pupil, vignetting,
)
from .rays import (
    RayBundle, collimated, concat, meridional_fan, point_source, pupil_points,
    single_ray,
)
from .surfaces import (
    AnnularAperture, Aperture, CircularAperture, Conic, ConicMirror,
    AbcdSurface, CoordinateBreak, DiffractionGrating, Flat, Mirror,
    ReflectiveGrating,
    Plane, RectangularAperture, Spherical, Stop, Surface, ThinLens, stop,
)
from .system import Entry, OpticalSystem, Placement, rotation_zyx

__version__ = "0.1.0"

__all__ = [
    "AIR", "VACUUM", "ConstantIndex", "Glass", "GlassCatalog", "Material",
    "available_catalogs", "parse_agf",
    "Aperture", "CircularAperture", "AnnularAperture", "RectangularAperture",
    "Surface", "Plane", "Stop", "stop", "Spherical", "Conic", "Flat", "Mirror",
    "ConicMirror", "ThinLens", "CoordinateBreak",
    "DiffractionGrating", "ReflectiveGrating", "AbcdSurface",
    "Placement",
    "RayBundle", "point_source", "collimated", "meridional_fan", "single_ray",
    "concat", "pupil_points",
    "OpticalSystem", "Entry", "rotation_zyx",
    "CompiledSystem", "Workspace", "trace_compiled", "rms_spot_radius",
    "transfer", "refraction", "thin_lens", "mirror", "system_matrix",
    "cardinal_points", "CardinalPoints", "paraxial_trace", "image_distance",
    "magnification", "system_matrix_compiled", "efl_compiled",
    "figure_3d", "write_html_3d",
    "quick_focus", "FocusResult", "Merit", "merit_rms_spot", "spot_matrix",
    "spot_vs_wavelength", "longitudinal_chromatic", "transverse_ray_fan",
    "plot_layout", "plot_layout_3d", "plot_spot", "plot_dispersion",
    "wavelength_to_rgb", "savefig",
    "to_din", "from_din", "din_transfer", "din_refraction", "din_thin_lens",
    "din_cardinal", "DinCardinal", "system_matrix_din", "cardinal_points_din",
    "Pupils", "pupils", "find_aperture_stop", "paraxial_rays", "vignetting",
    "aperture_data", "ray_through_pupil",
    "AberrationCoefficients", "aberration_polynomial", "fit_aberrations",
    "RayFan", "ray_fans", "SpotDiagram", "spot_diagram", "focal_shift",
    "lateral_color", "achromat_powers", "lens_radii",
    "GaussBeam", "focus_radius", "propagate", "beam_expander",
    "plot_spot_diagram", "plot_ray_fans", "plot_aberration_terms",
    "plot_focal_shift", "plot_beam",
]
