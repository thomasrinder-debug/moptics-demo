[English](README.md) · **Deutsch**

# moptics Designer Demo

**Raytracing und Optikdesign für Lehre und Labor. Unter Windows, kostenlos.**

[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6)](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
[![Release](https://img.shields.io/github/v/release/thomasrinder-debug/moptics-demo?include_prereleases&label=Release)](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
[![Lizenz: kostenlose Nutzung, alle Rechte vorbehalten](https://img.shields.io/badge/Lizenz-kostenlose%20Nutzung-lightgrey)](LICENSE.txt)

![Weißes Licht durch ein 60°-Prisma aus N-BK7: die 3D-Ansicht zeigt die Dispersion](docs/bilder/hero.gif)

<p align="center">
  <a href="https://github.com/thomasrinder-debug/moptics-demo/releases/latest"><img src="https://img.shields.io/badge/Setup%20herunterladen-Windows%20x64-0078D6?style=for-the-badge" alt="Setup für Windows x64 herunterladen"></a>
</p>

Linsen, Spiegel, Prismen und Gitter in eine Tabelle eintragen, und moptics
rechnet echte Strahlen hindurch: Fläche für Fläche nach dem
Brechungsgesetz, in drei Dimensionen und für mehrere Wellenlängen. Jede
Änderung in der Tabelle rechnet das Programm sofort neu; man sieht also
gleich, was ein anderer Radius, ein anderes Glas oder eine Verkippung im
Bild bewirkt. Ich habe das Programm für meine Optik-Vorlesungen und Labore an
der HAW Kiel geschrieben; mit dieser Demo können Sie es am eigenen PC
ausprobieren.

## Was kann moptics?

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/bilder/f_tabelle_de.png" alt="Linsen-Editor mit einem Achromaten">
<p><b>Linsentabelle.</b> Radius, Dicke, Glas, Konik, Verkippung und
Dezentrierung in einer Tabelle, mit Solves für die Randstrahlhöhe und
Rückgängig für jeden Schritt. Die Bedienung ist an gängige
Optikdesign-Programme angelehnt.</p>
</td>
<td width="50%" valign="top">
<img src="docs/bilder/f_3d.png" alt="3D-Ansichten: Newton-Teleskop, Faltspiegel, Achromat, Off-axis-Parabolspiegel">
<p><b>Layout in 2D und 3D.</b> Schnittzeichnung und eine 3D-Ansicht, die
sich mit der Maus drehen lässt, gefärbt nach Feld oder Wellenlänge, Export
als PNG. Gekippte und dezentrierte Elemente entstehen über Coordinate
Breaks.</p>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/bilder/f_spot_fan_de.png" alt="Spotdiagramm und Ray Fan des Achromaten">
<p><b>Spot und Querabweichung.</b> RMS- und GEO-Radius mit Airy-Scheibe,
Querabweichungskurven (Ray Fan), Verzeichnung, Farbquer- und
Farblängsfehler, dazu die Kenngrößen: Brennweiten, Haupt- und Brennpunkte,
Pupillen, Blendenzahl.</p>
</td>
<td valign="top">
<img src="docs/bilder/f_parameterkurve_de.png" alt="Parameterkurve: Strahlhöhe in der Bildebene über dem Radius der ersten Fläche">
<p><b>Parameterkurve (Universal Plot).</b> Einen beliebigen Wert der
Tabelle durch einen Bereich fahren und eine Größe darüber auftragen, etwa
die Strahlhöhe in der Bildebene über einem Radius. Die Werte lassen sich
als CSV speichern.</p>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/bilder/f_gitter_de.png" alt="Transmissionsgitter mit Linse dahinter">
<p><b>Gitter und ABCD-Flächen.</b> Transmissions- und Reflexionsgitter in
beliebiger Beugungsordnung, die Littrow-Aufstellung und ABCD-Flächen für
Elemente, die nur über ihre paraxiale Matrix beschrieben sind.</p>
</td>
<td valign="top">
<img src="docs/bilder/f_assistent_de.png" alt="Assistent: Aufgabe wählen">
<p><b>Assistent für Einsteiger.</b> Startsysteme aus wenigen Eckdaten:
Kollimator für eine Laserdiode, Fokussierlinse, Achromat, Kepler- und
Galilei-Fernrohr, Lupe, Newton-Teleskop.</p>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/bilder/f_glaskarte_de.png" alt="Glaskarte des SCHOTT-Katalogs">
<p><b>Glaskarte.</b> Der Katalog im Abbe-Diagramm mit den Gläsern des
Systems; ein Klick zeigt die Dispersionskurve. Die Demo bringt den
SCHOTT-Katalog und ein Augenmodell mit.</p>
</td>
<td valign="top">
<img src="docs/bilder/f_sprachen.png" alt="Menüleiste auf Deutsch und Englisch">
<p><b>Deutsch und Englisch, schneller Kern.</b> Die Oberfläche wechselt mit
einem Klick in der Statuszeile die Sprache. Die Strahldurchrechnung läuft in
einem kompilierten Rechenkern in Rust; eine typische Analyse dauert einige
zehn Millisekunden.</p>
</td>
</tr>
</table>

## In 3 Minuten zum ersten System

<table>
<tr>
<td width="33%" valign="top"><img src="docs/bilder/s1_de.png" alt="Schritt 1: Aufgabe wählen"><p><b>1. Aufgabe wählen.</b> Setup installieren, moptics starten und <i>Datei → Neu → Mit dem Assistenten …</i> wählen, zum Beispiel einen Achromaten.</p></td>
<td width="33%" valign="top"><img src="docs/bilder/s2_de.png" alt="Schritt 2: Eckdaten eingeben"><p><b>2. Eckdaten eingeben.</b> Brennweite, Öffnung, Feld und Gläser. Der Assistent rechnet daraus ein Startsystem.</p></td>
<td width="33%" valign="top"><img src="docs/bilder/s3_de.png" alt="Schritt 3: auswerten"><p><b>3. Auswerten und ändern.</b> Layout, Spotdiagramm und Kenngrößen stehen sofort da. Einen Radius ändern und den Spot beobachten.</p></td>
</tr>
</table>

Oder eines der Beispiele unter *Datei → Beispiele* öffnen: Achromat,
Newton-Teleskop, Faltspiegel, Off-axis-Parabolspiegel, Gitter und weitere.

## Für die Lehre

moptics ist aus Vorlesungen und Praktika zur technischen Optik entstanden.
Die Demo deckt typische Laborversuche schon ab:

- **Prisma in Minimalablenkung.** Ein 60°-Prisma aus N-BK7 wird im Strahl
  gedreht, aufgetragen ist die Ablenkung δ über dem Einfallswinkel ε₁.
  Strahldurchrechnung und Formel stimmen auf 10⁻¹³ Grad überein; aus dem
  Minimum folgt die Brechzahl (`examples/prisma_ablenkung.py`).

  <img src="docs/bilder/l_prisma_kurve.png" width="520" alt="Ablenkung über dem Einfallswinkel am 60°-Prisma">

- **Beugungsgitter.** Das Transmissionsgitter eines typischen Laborversuchs
  (O7) mit einer Linse dahinter und ein Reflexionsgitter in
  Littrow-Aufstellung, beide im Beispielmenü.
- **Kollimator für eine Laserdiode.** Wo genau muss die Diode hinter einer
  dicken Plankonvexlinse sitzen, und was bewirkt eine Dejustage um 0,1 mm?
  Der Assistent baut das System auf, `examples/kollimator_dick.py` rechnet
  dasselbe mit Matrizen.
- **Matrizen nach DIN 1335.** Die Python-Bibliothek `moptics` enthält Über-
  gangs- und Brechungsmatrizen mit der Vorzeichenregel der Norm; so können
  Studierende ihre eigene Rechnung prüfen:

  ```python
  import numpy as np
  from moptics import GlassCatalog, din_cardinal, din_refraction, din_transfer

  n = GlassCatalog("SCHOTT")["N-BK7"].nd    # 1,5168
  r, d = 5.862, 3.0                         # Radius, Mittendicke in mm
  # Plankonvexlinse, ebene Seite zur Diode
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

  <img src="docs/bilder/l_kollimator.png" width="620" alt="Kollimator mit dicker Linse">

## Die Grenzen der Demo

Die Demo ist zum Kennenlernen gedacht und für kleine Systeme in der Lehre.
Die Grenzen sind fest in den Rechenkern einkompiliert und gelten auch für
die Python-Bibliothek:

- **Höchstens 6 Flächen**, ohne Objekt und Bild; Coordinate Breaks zählen
  mit. Das reicht für Einzellinsen, Achromaten, Prismen, Gitter, Teleskope
  mit Spiegeln und viele Laboraufbauten.
- **Höchstens 99 Strahlen je Feld und Wellenlänge.** Spotdiagramm, Ray Fan
  und 3D-Ansicht richten sich danach.
- **Keine Optimierung.** Quick Focus, Schieberegler und Parameterkurve sind
  dabei; lokale und globale Optimierung gehören zur Vollversion.
- **Größere Systeme nur als Tabelle.** Dateien mit mehr Flächen öffnen sich
  mit einem Hinweis; die Tabelle lässt sich ansehen, aber nicht rechnen,
  ändern oder speichern.
- **Glaskataloge:** SCHOTT und ein Augenmodell (EYE).

<img src="docs/bilder/nur_lesen_de.png" width="620" alt="Ein Objektiv mit 14 Flächen öffnet sich in der Demo nur als Tabelle">

## Installation

**Setup (Windows 10/11, x64):** `moptics-designer-demo-<Version>-setup.exe`
von der
[Release-Seite](https://github.com/thomasrinder-debug/moptics-demo/releases/latest)
laden und starten. Es braucht keine Adminrechte und kein Python. Weil das
Programm nicht signiert ist, warnt Windows SmartScreen beim ersten Start:
*Weitere Informationen*, dann *Trotzdem ausführen*. Die Prüfsumme steht in
der `.sha256`-Datei daneben.

**Aus diesem Repository (Windows x64, Python 3.11 oder neuer):**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[gui]"
.venv\Scripts\python.exe -m moptics.gui
```

Der Rechenkern liegt als fertige Binärdatei `moptics/_kern.pyd` bei; Rust ist
nicht nötig. Tests: `pip install -e ".[gui,test]"`, dann `python -m pytest`.

Längen in mm, Wellenlängen in µm, Winkel in Grad. Das Licht läuft in +z; ein
Radius ist positiv, wenn der Krümmungsmittelpunkt rechts der Fläche liegt.

## Lizenz und Kontakt

Alle Rechte vorbehalten. Die kostenlose Nutzung der Demo ist erlaubt;
Veränderung und Weitergabe nicht. Einzelheiten in
[`LICENSE.txt`](LICENSE.txt). Die Glaskataloge sind Daten der Hersteller,
die Bibliotheken im Installationsprogramm (Python, Qt for Python, NumPy,
SciPy, Matplotlib, VTK, PyVista) stehen unter ihren eigenen Lizenzen; deren
Texte liegen nach der Installation im Programmordner unter
`_internal\Lizenzen`.

Prof. Dr.-Ing. Thomas Rinder, HAW Kiel,
[thomas.rinder@haw-kiel.de](mailto:thomas.rinder@haw-kiel.de). Fragen,
Anregungen und Fehlermeldungen sind willkommen.
