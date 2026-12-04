"""Variante des Pakets; nicht von Hand ändern.

``"alpha"``: voller Umfang. ``"demo"``: öffentliche Demo mit höchstens
:data:`DEMO_MAX_SURFACES` Flächen (alle Zeilen außer Objekt und Bild,
Coordinate Breaks zählen mit). Der Export mit dem Profil ``demo``
(``packaging/profile.toml``) ersetzt diese Datei durch
``packaging/demo/_profil.py``.
"""

PROFIL = "demo"
DEMO_MAX_SURFACES = 6
DEMO_MAX_RAYS = 99          # je Feld und Wellenlänge; fest im Demo-Kern
