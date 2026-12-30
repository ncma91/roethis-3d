# Röthis in 3D

Realistische 3D-Karte der Gemeinde Röthis (Vorarlberg, KG 92119) im Browser, gebaut aus offenen amtlichen Geodaten.

Die Karte erscheint nach der Veröffentlichung unter https://ncma91.github.io/roethis-3d/

## Online stellen

1. Auf GitHub ein leeres Repository anlegen. GitHub Pages braucht im Gratis-Tarif ein öffentliches Repository.
2. Unter *Settings → Pages → Source* **GitHub Actions** wählen.
3. Dieses Projekt pushen:
   ```
   git remote add origin https://github.com/<name>/roethis-3d.git
   git push -u origin main
   ```

Der Workflow `karte.yml` lädt dann die Daten, speichert sie als Commit in `data/`, baut die Karte und veröffentlicht sie. Neu laden: *Actions → Karte bauen und veröffentlichen → Run workflow → Geodaten neu herunterladen*.

## Lokal

```
pip install -r requirements.txt
python scripts/daten_holen.py      # Geodaten nach data/
python scripts/karte_bauen.py      # Kartendateien nach web/data/
python -m http.server -d web 8000  # http://localhost:8000
```

Test ohne Zugriff auf die amtlichen Server: `python tests/test_ablauf.py`

## Aufbau

| Pfad | Inhalt |
|---|---|
| `config.json` | Ort, Ausschnitt, Auflösung, Datenquellen |
| `data/kataster/` | Grundstücke und Nutzungsflächen (GeoPackage) |
| `data/hoehen/` | Gelände- und Oberflächenmodell, 1 m (GeoTIFF) |
| `data/luftbild_fein/` | Luftbild 10 cm, Kacheln 128 × 128 m |
| `data/osm/` | OpenStreetMap-Auszug |
| `data/autos/` | Erkannte Fahrzeuge (Lage, Größe, Farbe) |
| `data/luftbild/` | Luftbildkacheln, 512 × 512 m |
| `scripts/` | Abruf und Aufbereitung |
| `web/` | Viewer (three.js, ohne Build-Schritt) |

Koordinatensystem ist durchgehend EPSG:31254 (MGI / Austria GK West).

## Wie die Karte entsteht

- **Gelände:** Geländemodell, im Viewer auf 4 m gerastert (`gelaende_raster_m`), mit Luftbild überzogen.
- **Gebäude:** Der Laserscan liefert die Dachform (`scripts/gebaeude.py`), das Luftbild verfeinert sie (`scripts/bildabgleich.py`): Traufkanten und Höhensprünge werden auf die im Bild sichtbaren Kanten geschoben. Wandfarbe, Holzverschalung und Fenster sind **angedeutet** und nicht vermessen.
- **Entzerrtes Luftbild:** Ein normales Orthofoto ist nur am Boden lagetreu, hohe Dinge sind seitlich versetzt (hier bis etwa 1,5 m bei 10 m Höhe). Der Versatz wird je Haus aus den Dachkanten gemessen und herausgerechnet. Der frei werdende Bodenstreifen wird aus der Umgebung aufgefüllt.
- **Kirchtürme:** Eigene Modelle, Maße in `config.json` unter `tuerme`. Röthis und Weiler sind nach Fotos der Kirchen nachempfunden, Helmhöhen geschätzt. Dafins und Viktorsberg sind nur aus dem Luftbild abgeleitet.
- **Dachformen:** `scripts/dachform.py` sucht je Haus die einfachste Aufteilung in ebene Flächen, die den Laserscan erklärt (Firste, Kehlen, Stufen, Gauben). Teile des Katasterumrisses auf Geländehöhe (Höfe, Tiefgaragen, Terrassen) werden ausgespart.
- **Dachprüfung:** Jeder Bau vergleicht alle Dächer mit dem Laserscan. Auffällige (über 20 % der Fläche mehr als 0,5 m daneben) stehen mit Koordinaten in `web/data/dachpruefung.csv`. Meist verdecken dort Bäume das Dach.
- **Neubauten:** Häuser, die im Luftbild 2025 stehen, im Laserscan aber fehlen, sind in `config.json` (`neubauten`) von Hand eingetragen. Dachform und Höhe sind angenommen.
- **Kamine:** Im 10-cm-Luftbild an ihrem Schatten erkannt (`scripts/kamine.py`). Einzelne können fehlen oder falsch sein, die Höhe ist angenommen.
- **Nahansicht:** Gras, Ziegelreihen, Putz, Fensterläden, Türen und der Bodenstreifen am Haus sind angedeutet und keine Messdaten (`web/nah.js`).
- **Live-Standort:** Der Knopf unten rechts zeigt Position, Genauigkeit und Blickrichtung (`web/standort.js`). Die Position wird nur im Browser verwendet und nirgends hin übertragen.
- **Bäume:** Das Kronendach aus Oberflächen- minus Geländemodell wird in einzelne Bäume zerlegt (`scripts/vegetation.py`). Standort, Höhe und Kronenbreite stammen aus dem Laserscan, der Grundton aus dem Luftbild. Laub- oder Nadelbaum ist geschätzt.
- **Brücken und neue Hallen:** Ebene, erhöhte Flächen ohne Katastergebäude werden nicht als Bäume gewertet (`scripts/bauwerke.py`). Brücken (OpenStreetMap, Verkehrsflächen) bekommen ein eigenes Deck auf Höhe des Laserscans, die Deckdicke von 1,1 m ist angenommen. Hallen erhalten einen aus dem Laserscan abgeleiteten Umriss. Der ist auf etwa 1 m genau und kein amtlicher Gebäudeumriss.
- **Boden im Siedlungsbereich:** Luftbild mit 10 cm (`scripts/luftbild_fein.py`), wird nur rund um den Blickpunkt nachgeladen. Außerhalb 25 cm.
- **Orte, Routen, Suche:** Namen, Öffnungszeiten, Wander- und Radrouten, Fitnessparcours, Straßen und Adressen aus OpenStreetMap (`scripts/orte.py`). Angaben können veraltet sein; Korrekturen am besten direkt auf openstreetmap.org.
- **Autos:** Auf dem Luftbild erkannt (`scripts/autos_finden.py`), also so geparkt wie beim Flug 2025. Marke und Fahrtrichtung sind nicht erkennbar, die Modelle sind neutral.
- **Weinreben:** Zeilenrichtung, Abstand und Lage werden aus dem Streifenmuster im Luftbild gemessen.
- **Zäune, Hecken, Mauern:** Kartierte Objekte stammen aus OpenStreetMap. Weitere stehen **angedeutet** auf echten Gartengrenzen, mit Lücken bei Einfahrten und vorhandenen Hecken. Ob dort wirklich ein Zaun steht, ist nicht bekannt.
- **Straßenmöbel:** Bänke, Hydranten, Haltestellen, Masten, Pools usw. aus OpenStreetMap. Straßenlaternen sind fast alle **angenommen** (alle 38 m entlang der Ortsstraßen).

## Grenzen

- Echte Fassaden fehlen, weil die Quellen keine Fassadenbilder enthalten. Google Street View darf dafür nicht verwendet werden. Eigene Fotos oder Mapillary-Bilder (CC BY-SA) wären möglich.
- Neubauten nach dem Laserscan fehlen in 3D, sind aber eventuell im Luftbild sichtbar.
- Das Kataster ist ein Stichtagsstand und kein Ersatz für einen amtlichen Auszug.

Quellen und Lizenzen: [QUELLEN.md](QUELLEN.md)
