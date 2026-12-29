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
orte = f"""[out:json][timeout:170];(
nwr[amenity~"^(place_of_worship|grave_yard|school|kindergarten|library|townhall|fire_station|police|post_office|community_centre|arts_centre|theatre|social_facility|nursing_home|hospital|doctors|dentist|pharmacy|veterinary|restaurant|cafe|bar|pub|biergarten|fast_food|ice_cream|bank|atm|fuel|charging_station|car_wash|toilets|shelter|bbq|parking|vending_machine|drinking_water|fountain|bicycle_repair_station|public_bookcase|recycling|marketplace)$"]{b};
nwr[shop][name]{b};nwr[craft]{b};nwr[office][name]{b};nwr[tourism]{b};nwr[historic]{b};nwr[natural~"^(peak|spring|cave_entrance|waterfall|cliff)$"][name]{b};
nwr[leisure~"^(playground|sports_centre|sports_hall|stadium|pitch|track|fitness_station|swimming_area|swimming_pool|park|nature_reserve|dog_park|picnic_table|miniature_golf|disc_golf_course|horse_riding|bird_hide|firepit|water_park|garden)$"]{b};
nwr[sport]{b};nwr[emergency~"^(defibrillator|assembly_point|mountain_rescue)$"]{b};nwr[landuse~"^(cemetery|vineyard)$"]{b};
nwr[highway=bus_stop]{b};nwr[railway~"^(station|halt)$"]{b};nwr[man_made~"^(tower|cross|water_well|works)$"][name]{b};
nwr[waterway=waterfall]{b};nwr[place~"^(village|hamlet|suburb|locality|neighbourhood|isolated_dwelling|quarter|farm)$"][name]{b};
nwr["piste:type"]{b};nwr["addr:housenumber"]{b};
);out tags center;
relation[route~"^(hiking|foot|walking|bicycle|mtb|fitness_trail|running)$"]{b};out geom{b};"""


def hole(abfrage):
    for versuch in range(6):
        try:
            r = requests.post(SERVER[versuch % 2], data={"data": abfrage}, timeout=240, headers={
                "User-Agent": "roethis-3d/1.0 (https://github.com/ncma91/roethis-3d)"})
            r.raise_for_status()
            d = r.json()
            if d.get("remark"):
                raise ValueError(d["remark"])
            return d
        except (requests.RequestException, ValueError) as fehler:
            print("Versuch", versuch + 1, fehler)
            time.sleep(25)
    raise SystemExit("OpenStreetMap-Abfrage fehlgeschlagen.")


d = hole(abfrage)
ziel = Path("data/osm/osm.json")
ziel.parent.mkdir(parents=True, exist_ok=True)
elemente = [{k: e[k] for k in ("type", "id", "lat", "lon", "tags", "geometry") if k in e} for e in d["elements"]]
ziel.write_text(json.dumps({"stand": d["osm3s"]["timestamp_osm_base"], "elemente": elemente}, ensure_ascii=False), "utf-8")
print(len(elemente), "Objekte, Stand", d["osm3s"]["timestamp_osm_base"])
time.sleep(10)
d = hole(orte)
aus = []
for e in d["elements"]:
    q = {k: e[k] for k in ("type", "id", "tags") if k in e}
    m = e.get("center", e)
    if "lat" in m:
        q["lat"], q["lon"] = m["lat"], m["lon"]
    if e["type"] == "relation" and "route" in e.get("tags", {}):
        q["strecken"] = [m["geometry"] for m in e["members"] if m["type"] == "way" and m.get("geometry")]
    aus.append(q)
(ziel.parent / "orte.json").write_text(json.dumps({"stand": d["osm3s"]["timestamp_osm_base"], "elemente": aus}, ensure_ascii=False), "utf-8")
print(len(aus), "Orte, Adressen und Routen")
