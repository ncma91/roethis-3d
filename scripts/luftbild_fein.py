"""Lädt das Luftbild mit 10 cm für alle bebauten Bereiche nach data/luftbild_fein/."""
import io, json, sys, time
from pathlib import Path

import geopandas as gpd
import requests
import shapely
from PIL import Image

cfg = json.loads(Path("config.json").read_text("utf-8"))
bbox = json.loads(Path("data/stand.json").read_text("utf-8"))["bbox"]
f, q = cfg["luftbild_fein"], cfg["quellen"]
k, px = f["kachel_m"], round(f["kachel_m"] / f["aufloesung_m"])
gpkg = "data/kataster/kataster.gpkg"
gst, nfl = gpd.read_file(gpkg, layer="grundstuecke"), gpd.read_file(gpkg, layer="nutzung")
ort = gst[gst["KG"].astype(str).str.zfill(5) == cfg["kg_nummer"]].geometry.make_valid().union_all()
haus = nfl[(nfl["NS"].astype(int) == 41) & (nfl.area > 40)]
haus = haus[~haus.is_empty]
# Im Ort selbst mit Umfeld, in den Nachbarorten knapper um die Häuser
gebiet = shapely.union_all([haus[haus.intersects(ort)].buffer(f["umkreis_haeuser_m"]).union_all(),
                            haus.buffer(f.get("umkreis_nachbarorte_m", 5)).union_all()])
shapely.prepare(gebiet)
ziel = Path("data/luftbild_fein")
ziel.mkdir(parents=True, exist_ok=True)
liste = [(r, s) for r in range(int((bbox[3] - bbox[1]) // k)) for s in range(int((bbox[2] - bbox[0]) // k))
         if gebiet.intersects(shapely.box(bbox[0] + s*k, bbox[3] - (r+1)*k, bbox[0] + (s+1)*k, bbox[3] - r*k))]
print(len(liste), "Kacheln")
for nr, (r, s) in enumerate(liste):
    if (ziel / f"{r:02d}_{s:02d}.jpg").exists() and "--neu" not in sys.argv:
        continue
    w, n = bbox[0] + s * k, bbox[3] - r * k
    url = (f"{q['luftbild_wms']}&service=WMS&version=1.1.1&request=GetMap&layers={q['luftbild_layer']}&styles="
           f"&srs={cfg['crs']}&bbox={w},{n-k},{w+k},{n}&width={px}&height={px}&format=image/jpeg")
    for versuch in range(4):
        try:
            a = requests.get(url, timeout=90, headers={"User-Agent": "roethis-3d (Open-Data-Projekt)"})
            a.raise_for_status()
            bild = Image.open(io.BytesIO(a.content)).convert("RGB")
            assert bild.size == (px, px)
            break
        except (requests.RequestException, OSError, AssertionError) as fehler:
            print(r, s, fehler)
            time.sleep(5)
    else:
        raise SystemExit("Luftbild nicht ladbar")
    bild.save(ziel / f"{r:02d}_{s:02d}.jpg", quality=83)
    if nr % 50 == 0:
        print(nr, flush=True)
    time.sleep(.3)
(ziel / "stand.json").write_text(json.dumps({"kachel": k, "px": px, "kacheln": liste}))
