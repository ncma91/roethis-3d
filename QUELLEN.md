# Datenquellen

Die amtlichen Geodaten stehen unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.de). Die Namensnennung muss auf der Karte sichtbar bleiben.

| Daten | Herausgeber | Stand | Metadaten |
|---|---|---|---|
| Kataster (DKM), Vorarlberg, SHP | BEV | Stichtag 01.10.2026 | [Datensatz](https://data.bev.gv.at/geonetwork/srv/api/records/81ac49a9-c8e4-46c0-85c9-b086d71eeece) |
| Geländemodell ALS DTM, 1 m | BEV | Stichtag 15.09.2024 | [Datensatz](https://data.bev.gv.at/geonetwork/srv/api/records/5c2bcfbd-8491-423c-b85a-f8473f107da2) |
| Oberflächenmodell ALS DSM, 1 m | BEV | Stichtag 15.09.2024 | [Datensatz](https://data.bev.gv.at/geonetwork/srv/api/records/72dc3323-4707-48f2-9f75-bc2e15842ee5) |
| Luftbild Sommerflug 2025, 10 cm (WMS-Layer `ef2025_10cm`) | Land Vorarlberg | 2025 | [Datensatz](https://data.europa.eu/data/datasets/e774c9a4-3a9b-4114-b33c-6afe3f4f4b34) |

Der Stichtag der Höhenmodelle ist das Erstellungsdatum, nicht das Flugdatum.

## Ergänzende Quellen

- **OpenStreetMap** (`data/osm/`): © OpenStreetMap-Mitwirkende, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Abgerufen über die Overpass-API.
- **Kirchtürme:** Form nachempfunden nach Fotos auf Wikimedia Commons, u. a. [Pfarrkirche hl. Martin, Röthis](https://commons.wikimedia.org/wiki/File:Bruchatgasse_2_R%C3%B6this,_Pfarrkirche_hl_Martin_11.JPG) von Friedrich Böhringer. Die Fotos selbst werden nicht verwendet.
- **Autoerkennung:** YOLO11m-OBB von [Ultralytics](https://docs.ultralytics.com/tasks/obb) (AGPL-3.0). Der Trainingsdatensatz DOTA ist nur für akademische Zwecke freigegeben; Ultralytics bezieht das auf den Datensatz und nicht auf die Modelle. Das Modell liegt nicht im Repo, gespeichert sind nur die Ergebnisse. Vor einer kommerziellen Nutzung die Lizenz klären oder die Autos weglassen.

## Mögliche Verbesserungen

- **Feineres Gelände:** Das Land Vorarlberg hat Modelle mit 50 cm aus dem Laserscan 2023 ([Gelände](https://vogis.cnv.at/geonetwork/srv/api/records/bd8bc975-a1e9-4374-811f-5773c7a84e33), [Oberfläche](https://vogis.cnv.at/geonetwork/srv/api/records/3794f75b-958b-4f5b-a3e3-52288fb604d5)). Verlinkt ist dort nur ein Darstellungsdienst; Originalkacheln gibt es laut [Land Vorarlberg](https://vorarlberg.at/-/geodaten-des-vorarlberger-geografischen-informationssystems-vogis-nutzen) zum Download.
- **Neueres BEV-Gelände:** Das Geländemodell gibt es auch mit Stichtag 15.09.2025. Es passt erst dann, wenn auch das Oberflächenmodell vom selben Stichtag verwendet wird.

## Software

three.js 0.188.0 (MIT), siehe `web/lib/LICENSE-three.txt`.
