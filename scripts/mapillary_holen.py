"""Sucht Mapillary-Bilder, die Hauswände zeigen, und lädt die besten herunter.

Der Zugangsschlüssel kommt nur aus der Umgebungsvariable MAPILLARY_TOKEN.
Ergebnis in --ziel: bilder.json (alle Aufnahmen), waende.json (Wand -> passende Bilder), jpg/<id>.jpg
"""
import argparse, json, math, os, time
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import requests
import shapely
from pyproj import Transformer

API = os.environ.get("MAPILLARY_API", "https://graph.mapillary.com")
FELDER = ("id,captured_at,computed_geometry,geometry,computed_altitude,altitude,computed_compass_angle,compass_angle,"
          "computed_rotation,camera_parameters,camera_type,width,height,creator,sequence,quality_score")


def frage(sitzung, pfad, **param):
    for i in range(6):
        try:
            r = sitzung.get(f"{API}/{pfad}", params=param, timeout=90)
        except requests.RequestException:
            r = None
        if r is not None and r.ok:
            return r.json()
        if r is not None and r.status_code in (400, 401, 403) and "OAuth" in r.text:
            raise SystemExit("Mapillary lehnt den Zugangsschlüssel ab. Bitte das Secret MAPILLARY_TOKEN prüfen.")
        time.sleep(2 * 2 ** i)
    raise SystemExit(f"Mapillary antwortet nicht auf {pfad} (Status {getattr(r, 'status_code', 'keiner')}).")


def suche(sitzung, w, s, o, n, tiefe=0):
    """Volle Trefferlisten werden geviertelt, damit nichts abgeschnitten wird."""
    d = frage(sitzung, "images", bbox=f"{w:.6f},{s:.6f},{o:.6f},{n:.6f}", fields=FELDER, limit=2000).get("data", [])
    if len(d) < 1900 or tiefe > 5:
        return d
    x, y = (w + o) / 2, (s + n) / 2
    return [b for k in ((w, s, x, y), (x, s, o, y), (w, y, x, n), (x, y, o, n)) for b in suche(sitzung, *k, tiefe + 1)]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--config", default="config.json")
    a.add_argument("--daten", default="data", type=Path)
    a.add_argument("--ziel", default="mapillary", type=Path)
    a.add_argument("--max-bilder", default=500, type=int)
    a = a.parse_args()
    token = os.environ.get("MAPILLARY_TOKEN", "").strip()
    if not token:
        raise SystemExit("MAPILLARY_TOKEN fehlt.")
    api = requests.Session()
    api.headers["Authorization"] = f"OAuth {token}"
    cfg = json.loads(Path(a.config).read_text("utf-8"))
    bbox = json.loads((a.daten / "stand.json").read_text("utf-8"))["bbox"]
    grad = Transformer.from_crs(cfg["crs"], 4326, always_xy=True)
    meter = Transformer.from_crs(4326, cfg["crs"], always_xy=True)
    w, s, o, n = grad.transform_bounds(*bbox)
    x, y = np.linspace(w, o, 5), np.linspace(s, n, 3)
    funde = {b["id"]: b for i in range(4) for j in range(2) for b in suche(api, x[i], y[j], x[i + 1], y[j + 1])}
    bilder = []
    for b in funde.values():
        g = b.get("computed_geometry") or b.get("geometry")
        if g:
            b["x"], b["y"] = meter.transform(*g["coordinates"][:2])
            b["kugel"] = b.get("camera_type") in ("spherical", "equirectangular")
            bilder.append(b)
    a.ziel.mkdir(parents=True, exist_ok=True)
    (a.ziel / "bilder.json").write_text(json.dumps(bilder, ensure_ascii=False), "utf-8")
    jahre = Counter(time.gmtime(b.get("captured_at", 0) / 1000).tm_year for b in bilder)
    print(f"{len(bilder)} Aufnahmen, davon {sum(b['kugel'] for b in bilder)} mit 360°")
    print("Jahre:", dict(sorted(jahre.items())))
    if not bilder:
        return

    nfl = gpd.read_file(a.daten / "kataster/kataster.gpkg", layer="nutzung")
    haus = nfl[nfl["NS"].astype(int) == 41].explode(index_parts=False)
    haus = haus[haus.area > 45].geometry.make_valid()
    haus = haus[haus.geom_type == "Polygon"].reset_index(drop=True)
    haeuser = shapely.STRtree(haus.values)
    orte = shapely.points([[b["x"], b["y"]] for b in bilder])
    kameras = shapely.STRtree(orte)
    waende = []
    for h, poly in enumerate(haus):
        c = np.asarray(shapely.geometry.polygon.orient(poly.simplify(.3)).exterior.coords)[:, :2]
        for p, q in zip(c[:-1], c[1:]):
            lang = math.dist(p, q)
            if lang < 4:
                continue
            m, nrm = (p + q) / 2, np.array([q[1] - p[1], p[0] - q[0]]) / lang
            kandidaten = []
            for i in kameras.query(shapely.Point(m).buffer(35)):
                b = bilder[i]
                v = np.array([b["x"], b["y"]]) - m
                d = float(np.hypot(*v))
                frontal = float(v @ nrm) / max(d, .1)
                if d < 4 or d > 35 or frontal < .5:
                    continue
                if not b["kugel"]:  # Wandmitte muss im Bildwinkel liegen
                    richtung = b.get("computed_compass_angle", b.get("compass_angle"))
                    f = (b.get("camera_parameters") or [.85])[0]
                    if richtung is None:
                        continue
                    zur_wand = math.degrees(math.atan2(-v[0], -v[1]))
                    if abs((zur_wand - richtung + 180) % 360 - 180) > .85 * math.degrees(math.atan(.5 / max(f, .3))):
                        continue
                sicht = shapely.LineString([m + nrm * .5, [b["x"], b["y"]]])
                if len(haeuser.query(sicht, predicate="intersects")):
                    continue
                alter = max(0, 2026 - time.gmtime(b.get("captured_at", 0) / 1000).tm_year)
                guete = frontal * (b.get("quality_score") or .5) ** .3 / (1 + abs(d - 12) / 15) / (1 + alter / 12)
                kandidaten.append((round(guete, 4), b["id"]))
            if kandidaten:
                waende.append({"haus": h, "p": p.round(2).tolist(), "q": q.round(2).tolist(),
                               "bilder": sorted(kandidaten, reverse=True)[:6]})
    (a.ziel / "waende.json").write_text(json.dumps(waende), "utf-8")
    print(f"{len(waende)} Wände an {len({t['haus'] for t in waende})} von {len(haus)} Gebäuden sichtbar")

    # Bilder bevorzugen, die viele noch nicht abgedeckte Wandmeter gut zeigen
    nutzen = Counter()
    for t in waende:
        nutzen[t["bilder"][0][1]] += t["bilder"][0][0] * math.dist(t["p"], t["q"])
    wahl = [i for i, _ in nutzen.most_common(a.max_bilder)]
    (a.ziel / "jpg").mkdir(exist_ok=True)
    fertig = 0
    for i in wahl:
        ziel = a.ziel / "jpg" / f"{int(i)}.jpg"
        if not ziel.exists():
            url = frage(api, str(int(i)), fields="thumb_2048_url").get("thumb_2048_url")
            if not url:
                continue
            try:
                r = requests.get(url, timeout=90)  # bewusst ohne Zugangsschlüssel
                r.raise_for_status()
            except requests.RequestException:
                print(f"  Bild {int(i)} nicht ladbar, übersprungen")
                continue
            ziel.write_bytes(r.content)
        fertig += 1
    print(f"{fertig} von {len(wahl)} Bildern geladen ({len(nutzen)} wären für alle Wände nötig)")


if __name__ == "__main__":
    main()
