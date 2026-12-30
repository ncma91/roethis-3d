"""Verzeichnis aller freien Straßenbilder von Panoramax im Kartengebiet (nur Metadaten, keine Bilder)."""
import json, time
from pathlib import Path

import requests
from pyproj import Transformer

daten = Path(__file__).resolve().parent.parent / "data"
stand = json.loads((daten / "stand.json").read_text("utf-8"))
w, s, o, n = Transformer.from_crs(stand["crs"], 4326, always_xy=True).transform_bounds(*stand["bbox"])
alle, N = {}, 12
for i in range(N):
    for j in range(N):
        b = [w + (o - w) * i / N, s + (n - s) * j / N, w + (o - w) * (i + 1) / N, s + (n - s) * (j + 1) / N]
        r = requests.get("https://api.panoramax.xyz/api/search", params={"bbox": ",".join(f"{v:.6f}" for v in b), "limit": 1000},
                         headers={"User-Agent": "roethis-3d (github.com/ncma91/roethis-3d)"}, timeout=120)
        r.raise_for_status()
        f = r.json()["features"]
        if len(f) >= 1000:
            print("Achtung, Kachel voll:", b)
        for e in f:
            p = e["properties"]
            alle[e["id"]] = dict(id=e["id"], lon=e["geometry"]["coordinates"][0], lat=e["geometry"]["coordinates"][1], richtung=p.get("view:azimuth"),
                                 zeit=p.get("datetime"), lizenz=p.get("license"), urheber=p.get("geovisio:producer"), serie=e.get("collection"),
                                 innen=p.get("pers:interior_orientation"), projektion={k: v for k, v in p.items() if k.startswith("proj") or k.startswith("pano")},
                                 xmp={k: v for k, v in (p.get("exif") or {}).items() if "GPano" in k}, bild=e["assets"]["hd"]["href"], mittel=e["assets"]["sd"]["href"])
        time.sleep(.5)
(daten / "panoramax.json").write_text(json.dumps(sorted(alle.values(), key=lambda e: e["zeit"] or ""), ensure_ascii=False, indent=0), "utf-8")
print(len(alle), "Bilder")
