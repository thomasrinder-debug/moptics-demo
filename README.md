**English** · [Deutsch](README.de.md)

# moptics Designer Demo

**Ray tracing and optical design for teaching and the optics lab. For Windows, free of charge.**

[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6)](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
[![Release](https://img.shields.io/github/v/release/thomasrinder-debug/moptics-demo?include_prereleases&label=release)](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
[![License: free use, all rights reserved](https://img.shields.io/badge/license-free%20use-lightgrey)](LICENSE.txt)

![White light through a 60° prism made of N-BK7: the 3D view shows the dispersion](docs/bilder/hero.gif)

<p align="center">
  <a href="https://github.com/thomasrinder-debug/moptics-demo/releases/latest"><img src="https://img.shields.io/badge/Download%20setup-Windows%20x64-0078D6?style=for-the-badge" alt="Download setup for Windows x64"></a>
</p>

Enter lenses, mirrors, prisms and gratings in a table, and moptics traces
real rays through them: surface by surface with Snell's law, in three
dimensions and for several wavelengths. Every change in the table is
recalculated at once, so you see right away what a different radius, glass
or tilt does to the image. I wrote the program for my optics lectures and
labs at HAW Kiel; this demo lets you try it on your own PC.

## What can moptics do?

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/bilder/f_tabelle.png" alt="Lens data editor with an achromat">
<p><b>Lens table.</b> Radius, thickness, glass, conic constant, tilt and
decentre in one table, with solves for marginal ray height and an
undo for every step. The handling follows common optical design
programs.</p>
</td>
<td width="50%" valign="top">
<img src="docs/bilder/f_3d.png" alt="3D views of a Newtonian telescope, fold mirror, achromat and off-axis parabola">
<p><b>Layout in 2D and 3D.</b> Section drawing and a 3D view you can rotate
with the mouse, coloured by field or wavelength, exported as PNG. Tilted and
decentred elements are entered with coordinate breaks.</p>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/bilder/f_spot_fan.png" alt="Spot diagram and ray fan of the achromat">
<p><b>Spot diagram and ray aberrations.</b> RMS and GEO radius with the Airy
disk, ray fans, distortion, lateral and longitudinal colour, and the
first-order data: focal lengths, cardinal points, pupils, f-number.</p>
</td>
<td valign="top">
<img src="docs/bilder/f_parameterkurve.png" alt="Parameter curve: image height over the radius of the first surface">
<p><b>Parameter curves (universal plot).</b> Vary any value of the table over a range and plot
a result against it, for example the ray height in the image plane against a
radius. The values can be saved as CSV.</p>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/bilder/f_gitter.png" alt="Transmission grating with a lens behind it">
<p><b>Gratings and ABCD surfaces.</b> Transmission and reflection gratings
in any diffraction order, the Littrow mount, and ABCD surfaces for elements
that are described only by their paraxial matrix.</p>
</td>
<td valign="top">
<img src="docs/bilder/f_assistent.png" alt="Assistant: choose a task">
<p><b>Assistant for beginners.</b> Starting systems from a few key data:
collimator for a laser diode, focusing lens, achromat, Keplerian and
Galilean telescope, magnifier, Newtonian telescope.</p>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/bilder/f_glaskarte.png" alt="Glass map of the SCHOTT catalogue">
<p><b>Glass map.</b> The catalogue in the Abbe diagram with the glasses of
the system marked; click a glass for its dispersion curve. The demo includes
the SCHOTT catalogue and an eye model.</p>
</td>
<td valign="top">
<img src="docs/bilder/f_sprachen.png" alt="Menu bar in German and English">
<p><b>English and German, fast core.</b> Switch the user interface with one
click in the status bar. The ray tracing runs in a compiled core written in
Rust; a typical analysis takes a few tens of milliseconds.</p>
</td>
</tr>
</table>

## Your first system in 3 minutes

<table>
<tr>
<td width="33%" valign="top"><img src="docs/bilder/s1.png" alt="Step 1: choose a task"><p><b>1. Choose a task.</b> Install the setup, start moptics and pick <i>File → New → With the Assistant</i>, for example an achromat.</p></td>
<td width="33%" valign="top"><img src="docs/bilder/s2.png" alt="Step 2: enter key data"><p><b>2. Enter key data.</b> Focal length, aperture, field and glasses. The assistant computes a starting system from them.</p></td>
<td width="33%" valign="top"><img src="docs/bilder/s3.png" alt="Step 3: analyse"><p><b>3. Analyse and change.</b> Layout, spot diagram and characteristics are there at once. Change a radius and watch the spot.</p></td>
</tr>
</table>

Or open one of the examples under *File → Examples*: achromat, Newtonian
telescope, fold mirror, off-axis parabola, gratings and more.

## For teaching

moptics grew out of lectures and lab courses in technical optics. The demo
already covers typical lab experiments:

- **Prism at minimum deviation.** A 60° prism made of N-BK7 is turned in the
  beam, and the deviation δ is plotted against the angle of incidence ε₁.
  The ray trace and the formula agree to 10⁻¹³ degrees; the refractive index
  follows from the minimum (`examples/prisma_ablenkung.py`).

  <img src="docs/bilder/l_prisma_kurve.png" width="520" alt="Deviation over the angle of incidence for a 60° prism">

- **Diffraction grating.** The transmission grating of a typical lab
  experiment (O7) with a lens behind it, and a reflection grating in the Littrow
  mount, both in the example menu.
- **Collimator for a laser diode.** Where exactly does the diode have to sit
  behind a thick plano-convex lens, and what does a misalignment of 0.1 mm
  do? The assistant builds the system, `examples/kollimator_dick.py` does the
  same calculation with matrices.
- **Matrices according to DIN 1335.** The Python library `moptics` contains
  the transfer and refraction matrices with the sign convention of the
  standard, so that students can check their own calculations:

  ```python
  import numpy as np
  from moptics import GlassCatalog, din_cardinal, din_refraction, din_transfer

  n = GlassCatalog("SCHOTT")["N-BK7"].nd    # 1.5168
  r, d = 5.862, 3.0                         # radius, centre thickness in mm
  # plano-convex lens, plane side towards the diode
  M = (din_refraction(-r, n, 1.0) @ din_transfer(d)
       @ din_refraction(np.inf, 1.0, n))
  print(din_cardinal(M))
  ```

  ```text
  M = [[1, -1.97785], [0.088161, 0.825631]]
  f' = 11.3429 mm, f = -11.3429 mm
  s_EF = -9.3650, s_EH = +1.9778, s_EK = +1.9778 mm
  s_AF' = +11.3429, s_AH' = +0.0000, s_AK' = +0.0000 mm
  ```

  <img src="docs/bilder/l_kollimator.png" width="620" alt="Collimator with a thick lens">

## Limits of the demo

The demo is meant for getting to know the program and for small systems in
teaching. The limits are compiled into the ray-tracing core and also apply
when you use the Python library:

- **At most 6 surfaces**, not counting object and image; coordinate breaks
  count. That is enough for single lenses, achromats, prisms, gratings,
  telescopes with mirrors and many lab setups.
- **At most 99 rays per field and wavelength.** Spot diagram, ray fan and 3D
  view adapt to this.
- **No optimisation.** Quick Focus, sliders and parameter curves are
  included; local and global optimisation belong to the full version.
- **Larger systems as a table only.** Files with more surfaces open with a
  notice; you can look at the table, but not analyse, change or save it.
- **Glass catalogues:** SCHOTT and an eye model (EYE).

<img src="docs/bilder/nur_lesen.png" width="620" alt="A lens with 14 surfaces opens in the demo as a table only">

## Installation

**Setup (Windows 10/11, x64):** download
`moptics-designer-demo-<version>-setup.exe` from the
[release page](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
and run it. No administrator rights and no Python needed. The program is not
signed, so Windows SmartScreen warns on the first start: click *More info*,
then *Run anyway*. The checksum is in the `.sha256` file next to it.

**From this repository (Windows x64, Python 3.11 or later):**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[gui]"
.venv\Scripts\python.exe -m moptics.gui
```

The ray-tracing core ships as the binary `moptics/_kern.pyd`; Rust is not
required. Tests: `pip install -e ".[gui,test]"`, then `python -m pytest`.

Lengths are in mm, wavelengths in µm, angles in degrees. Light travels in +z;
a radius is positive when the centre of curvature lies to the right of the
surface.

## License and contact

All rights reserved. Free use of the demo is permitted; modification and
redistribution are not. Details in [`LICENSE.txt`](LICENSE.txt). The glass
catalogues are data of the manufacturers; the libraries in the installer
(Python, Qt for Python, NumPy, SciPy, Matplotlib, VTK, PyVista) keep their
own licenses, whose texts are installed in the program folder under
`_internal\Lizenzen`.

Prof. Dr.-Ing. Thomas Rinder, HAW Kiel (Kiel University of Applied Sciences,
Germany), [thomas.rinder@haw-kiel.de](mailto:thomas.rinder@haw-kiel.de).
Questions, suggestions and reports of errors are welcome.
