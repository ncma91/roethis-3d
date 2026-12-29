"""Lädt Straßenmöbel, Zäune, Leitungen und Wege aus OpenStreetMap nach data/osm/osm.json (Lizenz ODbL)."""
import json, time
from pathlib import Path

import requests
from pyproj import Transformer

SERVER = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
stand = json.loads(Path("data/stand.json").read_text("utf-8"))
w, s, o, n = Transformer.from_crs(stand["crs"], 4326, always_xy=True).transform_bounds(*stand["bbox"])
b = f"({s:.6f},{w:.6f},{n:.6f},{o:.6f})"
abfrage = f"""[out:json][timeout:120];(
node[highway~"^(street_lamp|crossing|bus_stop|traffic_signals)$"]{b};
node[amenity~"^(bench|waste_basket|post_box|fountain|drinking_water|recycling)$"]{b};
node[power~"^(tower|pole)$"]{b};node[man_made~"^(utility_pole|mast|flagpole)$"]{b};
node[historic~"^(wayside_cross|wayside_shrine)$"]{b};node[emergency=fire_hydrant]{b};
node[playground]{b};node[tourism=information]{b};
way[barrier]{b};way[power~"^(line|minor_line)$"]{b};way[highway]{b};way[waterway]{b};
way[leisure~"^(playground|pitch|swimming_pool)$"]{b};way[amenity~"^(parking|fountain)$"]{b};
way[landuse~"^(vineyard|orchard|cemetery)$"]{b};
);out geom;"""
for versuch in range(6):
    try:
        r = requests.post(SERVER[versuch % 2], data={"data": abfrage}, timeout=180, headers={
            "User-Agent": "roethis-3d/1.0 (https://github.com/ncma91/roethis-3d)"})
        r.raise_for_status()
        d = r.json()
        if d.get("remark"):
            raise ValueError(d["remark"])
        break
    except (requests.RequestException, ValueError) as fehler:
        print("Versuch", versuch + 1, fehler)
        time.sleep(20)
else:
    raise SystemExit("OpenStreetMap-Abfrage fehlgeschlagen.")
ziel = Path("data/osm/osm.json")
ziel.parent.mkdir(parents=True, exist_ok=True)
elemente = [{k: e[k] for k in ("type", "id", "lat", "lon", "tags", "geometry") if k in e} for e in d["elements"]]
ziel.write_text(json.dumps({"stand": d["osm3s"]["timestamp_osm_base"], "elemente": elemente}, ensure_ascii=False), "utf-8")
print(len(elemente), "Objekte, Stand", d["osm3s"]["timestamp_osm_base"])
