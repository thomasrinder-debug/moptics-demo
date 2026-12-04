# moptics Designer Demo

**Optikdesign am PC: Linsen, Spiegel und Blenden in eine Tabelle eintragen
und sofort sehen, was das Licht macht.**

![Hauptfenster: Linse mit 90°-Faltspiegel, Layout, Spotdiagramm und Kenngrößen](docs/bilder/hauptfenster.png)

moptics rechnet echte Strahlen durch Ihr System, Fläche für Fläche nach dem
Brechungsgesetz, in drei Dimensionen und für mehrere Wellenlängen. Jede
Änderung im Linsen-Editor rechnet das Programm sofort neu: Radius ändern,
und Layout, Spotdiagramm und Brennweite stehen nach Sekundenbruchteilen
neu da. Der Rechenkern ist in Rust geschrieben.

Autor: Prof. Dr.-Ing. Thomas Rinder, HAW Kiel
([thomas.rinder@haw-kiel.de](mailto:thomas.rinder@haw-kiel.de))

**[Installationsprogramm herunterladen](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)**
(Windows 10/11, x64) · *English version below.*

## Was moptics kann

### Systeme in 3D

![3D-Ansicht: Achromat, Newton-Teleskop, Faltspiegel, Off-axis-Parabolspiegel](docs/bilder/3d.png)

Linsen und Spiegel mit Kegelschnitt-Flächen (Parabel, Hyperbel, Ellipse),
ideale Linsen, gekippte und dezentrierte Elemente über Coordinate Breaks,
Gitter und ABCD-Flächen. Die
3D-Ansicht lässt sich mit der Maus drehen und zoomen, als PNG speichern und
nach Feld oder Wellenlänge einfärben.

### Bildfehler sehen und messen

![Spotdiagramm für drei Felder und drei Wellenlängen](docs/bilder/spotdiagramm.png)

Das **Spotdiagramm** zeigt für jedes Feld, wo die Strahlen in der
Bildebene landen, mit RMS- und GEO-Radius und dem Airy-Radius als Kreis.
Daneben stehen **Ray Fan** (Querabweichungskurven), **Bildfehler**
(Verzeichnung, Farbquer- und Farblängsfehler) und die **Kenngrößen**:
Brennweiten, Haupt- und Brennpunkte, Pupillen, Blendenzahl.

![Ray Fan: Querabweichung über der Pupillenkoordinate](docs/bilder/rayfan.png)

![Verzeichnung, Farbquerfehler und Farblängsfehler](docs/bilder/bildfehler.png)

### Glas auswählen

![Glaskarte des SCHOTT-Katalogs mit den Gläsern im System](docs/bilder/glaskarte.png)

Die **Glaskarte** trägt den Katalog im Abbe-Diagramm auf und markiert die
Gläser des Systems; ein Klick zeigt die Dispersionskurve. Die Demo bringt
den SCHOTT-Katalog und ein Augenmodell (EYE) mit.

### Fokussieren und Parameter variieren

**Quick Focus** stellt die Bildebene auf den kleinsten Spot, der
**Schieberegler** ändert einen Wert stufenlos und zeigt die Wirkung live.

![Parameterkurve: Strahlhöhe in der Bildebene über dem Radius der ersten Fläche](docs/bilder/parameterkurve.png)

Die **Parameterkurve** fährt einen Wert durch einen Bereich und zeichnet
eine Größe darüber auf, zum Beispiel die Strahlhöhe in der Bildebene über
dem Radius der ersten Fläche. Die Werte lassen sich als CSV speichern.

### Mit dem Assistenten anfangen

![Assistent: Aufgabe wählen, Eckdaten eingeben, Startsystem übernehmen](docs/bilder/assistent.png)

Der **Assistent** baut Startsysteme aus wenigen Eckdaten: Kollimator für eine
Laserdiode, Fokussierlinse, Achromat, Kepler- und Galilei-Fernrohr, Lupe,
Newton-Teleskop. Wer lieber selbst baut, schaltet oben links auf
**Experte**.

Dazu kommen ein Prüfbericht, der auf Probleme im System hinweist (Strahlen,
die eine Fläche verfehlen, Totalreflexion, fehlende Blende), Rückgängig für
jeden Schritt, eine Zemax-ähnliche Vorzeichenkonvention und eine deutsche
und englische Oberfläche.

## Die Grenzen der Demo

Die Demo zeigt den Designer mit diesen Grenzen. Sie sind fest in den
Rechenkern einkompiliert und gelten auch für die Python-Bibliothek:

- **Höchstens 6 Flächen.** Gezählt werden alle Zeilen des Linsen-Editors außer
  Objekt und Bild; Coordinate Breaks zählen mit.
- **Höchstens 99 Strahlen je Feld und Wellenlänge.** Spotdiagramm, Ray Fan
  und 3D-Ansicht richten sich danach.
- **Keine Optimierung.** Optimieren (lokal und global) gehört zur
  Vollversion; Quick Focus, Schieberegler und Parameterkurve sind dabei.
- **Größere Systeme nur als Tabelle.** Dateien mit mehr Flächen lassen sich
  öffnen und ansehen, aber nicht rechnen, ändern oder speichern.
- **Glaskataloge:** SCHOTT und EYE.

![Bertele-Objektiv mit 14 Flächen: in der Demo nur als Tabelle](docs/bilder/nur_lesen.png)

## Installation

**Mit dem Installationsprogramm (Windows 10/11, x64):**
`moptics-designer-demo-<Version>-setup.exe` von der
[Release-Seite](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
laden und starten. Es braucht keine Adminrechte und kein Python. Weil das
Programm nicht signiert ist, warnt Windows SmartScreen beim ersten Start:
„Weitere Informationen“, dann „Trotzdem ausführen“. Die Prüfsumme steht in
der `.sha256`-Datei daneben.

**Aus diesem Repository (Windows x64, Python 3.11 oder neuer):**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[gui]"
.venv\Scripts\python.exe -m moptics.gui
```

Der Rechenkern liegt als fertige Binärdatei `moptics/_kern.pyd` bei; Rust ist
nicht nötig. Tests: `pip install -e ".[gui,test]"`, dann `python -m pytest`.

## Erste Schritte

- **Datei → Beispiele:** Achromat, Newton-Teleskop, Faltspiegel,
  Off-axis-Parabolspiegel, Beugungsgitter und andere.
- **Datei → Neu → Mit dem Assistenten …:** Aufgabe wählen, Eckdaten eingeben,
  Startsystem übernehmen.
- **Sprache:** Knöpfe DE und EN unten rechts in der Statuszeile.
- Längen in mm, Wellenlängen in µm, Winkel in Grad. Vorzeichen wie in Zemax:
  Licht läuft in +z, Radius > 0 bei Krümmungsmittelpunkt rechts der Fläche.

Die Python-Bibliothek `moptics` lässt sich auch ohne Oberfläche nutzen
(mit denselben Grenzen); `examples/` zeigt Beispiele.

## Lizenz

Alle Rechte vorbehalten. Die kostenlose Nutzung ist erlaubt; Veränderung und
Weitergabe nicht. Einzelheiten in [`LICENSE.txt`](LICENSE.txt). Die
Glaskataloge sind Daten der Hersteller, die Bibliotheken im
Installationsprogramm (Python, Qt for Python, NumPy, SciPy, Matplotlib, VTK,
PyVista) stehen unter ihren eigenen Lizenzen; deren Texte liegen nach der
Installation im Programmordner unter `_internal\Lizenzen`.

---

# moptics Designer Demo (English)

**Optical design on the PC: enter lenses, mirrors and stops in a table and
see at once what the light does.**

moptics traces real rays through your system, surface by surface with
Snell's law, in three dimensions and for several wavelengths. Every change
in the lens data editor is recalculated immediately: change a radius, and
layout, spot diagram and focal length are updated within a fraction of a
second. The ray-tracing core is written in Rust. The screenshots above show the German user
interface; switch to English with the EN button in the status bar.

Author: Prof. Dr.-Ing. Thomas Rinder, HAW Kiel (Kiel University of Applied
Sciences, Germany)

**[Download the installer](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)**
(Windows 10/11, x64)

## Features

- **Systems in 3D:** lenses and mirrors with conic surfaces, ideal
  lenses, tilted and decentred elements via coordinate breaks, gratings and ABCD surfaces. The
  3D view rotates and zooms with the mouse and exports to PNG.
- **Image quality:** spot diagram with RMS, GEO and Airy radius, ray fans,
  distortion, lateral and longitudinal colour, first-order data (focal
  lengths, cardinal points, pupils, f-number).
- **Glass map:** the catalogue in the Abbe diagram with the glasses of the
  system marked; click for the dispersion curve. The demo includes SCHOTT and
  an eye model (EYE).
- **Focusing and parameters:** Quick Focus, sliders with live update, and
  parameter curves with CSV export.
- **Assistant:** starting systems from a few key data: collimator for a
  laser diode, focusing lens, achromat, Keplerian and Galilean telescope,
  magnifier, Newtonian telescope. Switch to **Expert** to build your own.
- System check report, undo for every step, Zemax-like sign convention,
  German and English user interface.

## Limits of the demo

The limits are compiled into the ray-tracing core and also apply to the
Python library:

- **At most 6 surfaces.** All rows of the lens data editor count except
  object and image; coordinate breaks count.
- **At most 99 rays per field and wavelength.** Spot diagram, ray fan and
  3D view adapt to this.
- **No optimisation.** Local and global optimisation belong to the full
  version; Quick Focus, sliders and parameter curves are included.
- **Larger systems as a table only.** Files with more surfaces can be opened
  and viewed, but not analysed, changed or saved.
- **Glass catalogues:** SCHOTT and EYE.

## Installation

**Installer (Windows 10/11, x64):** download
`moptics-designer-demo-<version>-setup.exe` from the
[release page](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
and run it. No administrator rights and no Python needed. The program is not
signed, so Windows SmartScreen warns on first start: "More info", then
"Run anyway". The checksum is in the `.sha256` file next to it.

**From this repository (Windows x64, Python 3.11 or later):**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[gui]"
.venv\Scripts\python.exe -m moptics.gui
```

The ray-tracing core ships as the binary `moptics/_kern.pyd`; Rust is not
required.

## License

All rights reserved. Free use is permitted; modification and redistribution
are not. See [`LICENSE.txt`](LICENSE.txt). The glass catalogues are data of
the manufacturers; the libraries in the installer keep their own licenses
(texts in the program folder under `_internal\Lizenzen`).
