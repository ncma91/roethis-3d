"""Lädt Kataster, Höhenmodelle und Luftbild für die Ortschaft nach data/.

Aufruf:  python scripts/daten_holen.py [--config config.json] [--ziel data] [--cache cache]
"""
import argparse, io, json, math, os, shutil, time, zipfile
from pathlib import Path

import requests

# PROJ kann amtliche Transformationsgitter nachladen (genauere Lage). Ist der Server nicht
# erreichbar, muss das abgeschaltet sein, sonst liefert PROJ ungültige Koordinaten.
# Den verbleibenden Versatz gleicht karte_bauen.py über die Gebäude aus.
if "PROJ_NETWORK" not in os.environ:
    try:
        ok = requests.head("https://cdn.proj.org/files.geojson", timeout=10).ok
    except requests.RequestException:
        ok = False
    os.environ["PROJ_NETWORK"] = "ON" if ok else "OFF"
    print("PROJ-Gitter:", "werden bei Bedarf geladen" if ok else "nicht erreichbar, einfache Transformation")
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "3")

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_bounds

AGENT = {"User-Agent": "roethis-3d (Open-Data-Projekt)"}


def hole(url, versuche=4, **kw):
    for i in range(versuche):
        try:
            r = requests.get(url, headers=AGENT, timeout=120, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as fehler:
            if i == versuche - 1:
                raise SystemExit(f"Download fehlgeschlagen: {url}\n{fehler}")
            time.sleep(3 * (i + 1))


def lade_datei(url, ziel):
    if ziel.exists():
        print("  aus Cache:", ziel.name)
        return
    ziel.parent.mkdir(parents=True, exist_ok=True)
    teil = ziel.with_suffix(".teil")
    with hole(url, stream=True) as r, open(teil, "wb") as f:
        shutil.copyfileobj(r.raw, f, 1 << 20)
    teil.rename(ziel)


def entpacke(quelle, ziel, tiefe=0):
    """Entpackt nur Grundstücke (GST) und Nutzungsflächen (NFL), auch aus ZIPs im ZIP."""
    with zipfile.ZipFile(quelle) as z:
        for info in z.infolist():
            name = Path(info.filename).name
            if name.lower().endswith(".zip") and tiefe < 2:
                entpacke(io.BytesIO(z.read(info)), ziel, tiefe + 1)
            elif name and ("GST" in name.upper() or "NFL" in name.upper()):
                (ziel / name).write_bytes(z.read(info))


def lies_layer(ordner, kuerzel, crs, bbox=None, nur_kg=None):
    teile = []
    for shp in sorted(p for p in ordner.iterdir() if p.suffix.lower() == ".shp" and kuerzel in p.name.upper()):
        if nur_kg and shp.name[:5].isdigit() and shp.name[:5] != nur_kg:
            continue
        g = gpd.read_file(shp, bbox=bbox)
        if nur_kg:
            g = g[g["KG"].astype(str).str.zfill(5) == nur_kg]
        if len(g):
            # Die .prj beschreibt GK West ohne EPSG-Code; Koordinaten sind bereits EPSG:31254.
            teile.append(g.set_crs(crs, allow_override=True))
    if not teile:
        raise SystemExit(f"Keine {kuerzel}-Daten gefunden (KG {nur_kg}, Ausschnitt {bbox}).")
    return gpd.GeoDataFrame(pd.concat(teile, ignore_index=True), crs=crs)


def kataster(cfg, ziel, cache):
    print("1/3 Kataster")
    url = cfg["quellen"]["kataster_zip"]
    archiv = cache / url.rsplit("/", 1)[-1]
    lade_datei(url, archiv)
    roh = cache / (archiv.stem + "_shp")
    if not roh.exists():
        tmp = cache / (archiv.stem + "_tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        entpacke(archiv, tmp)
        tmp.rename(roh)
    ort = lies_layer(roh, "GST", cfg["crs"], nur_kg=cfg["kg_nummer"])
    p, k = cfg["puffer_m"], cfg["kachel_m"]
    w, s, o, n = ort.total_bounds
    bbox = (math.floor((w - p) / k) * k, math.floor((s - p) / k) * k,
            math.ceil((o + p) / k) * k, math.ceil((n + p) / k) * k)
    print(f"  Ausschnitt {bbox}: {(bbox[2]-bbox[0])/1000:.1f} x {(bbox[3]-bbox[1])/1000:.1f} km")
    if (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) > 60e6:
        raise SystemExit("Ausschnitt ist größer als 60 km² - bitte KG-Nummer prüfen.")
    gst = lies_layer(roh, "GST", cfg["crs"], bbox)
    nfl = lies_layer(roh, "NFL", cfg["crs"], bbox)
    aus = ziel / "kataster"
    aus.mkdir(parents=True, exist_ok=True)
    gpkg = aus / "kataster.gpkg"
    gpkg.unlink(missing_ok=True)
    gst.to_file(gpkg, layer="grundstuecke", driver="GPKG")
    nfl.to_file(gpkg, layer="nutzung", driver="GPKG")
    print(f"  {len(gst)} Grundstücke, {(nfl['NS'].astype(int) == 41).sum()} Gebäudeflächen")
    return bbox


def hoehen(cfg, ziel, bbox, name, vorlage):
    """Liest nur den nötigen Ausschnitt aus den 50-km-Kacheln (COG, HTTP-Range)."""
    b, h = int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])
    trans = from_origin(bbox[0], bbox[3], 1, 1)
    ergebnis = np.full((h, b), np.nan, "float32")
    w, s, o, n = transform_bounds(cfg["crs"], "EPSG:3035", *bbox, densify_pts=21)
    if not np.isfinite([w, s, o, n]).all():
        raise SystemExit("Koordinatenumrechnung fehlgeschlagen (PROJ_NETWORK=OFF probieren).")
    w, s, o, n = w - 20, s - 20, o + 20, n + 20
    for tn in range(int(s // 50000) * 50000, int(n) + 1, 50000):
        for te in range(int(w // 50000) * 50000, int(o) + 1, 50000):
            url = vorlage.format(n=tn, e=te)
            print("  ", name, url.rsplit("/", 1)[-1])
            with rasterio.open(url) as q:
                fenster = q.window(max(w, te), max(s, tn), min(o, te + 50000), min(n, tn + 50000))
                fenster = fenster.round_offsets().round_lengths()
                daten = q.read(1, window=fenster).astype("float32")
                if q.nodata is not None:
                    daten[daten == q.nodata] = np.nan
                daten[(daten < -100) | (daten > 5000)] = np.nan
                teil = np.full_like(ergebnis, np.nan)
                reproject(daten, teil, src_transform=q.window_transform(fenster), src_crs="EPSG:3035",
                          dst_transform=trans, dst_crs=cfg["crs"], src_nodata=np.nan, dst_nodata=np.nan,
                          resampling=Resampling.bilinear)
                ergebnis = np.where(np.isnan(ergebnis), teil, ergebnis)
    fehlt = np.isnan(ergebnis).mean()
    if fehlt > 0.2:
        raise SystemExit(f"{name}: {fehlt:.0%} des Ausschnitts ohne Höhenwerte.")
    aus = ziel / "hoehen"
    aus.mkdir(parents=True, exist_ok=True)
    with rasterio.open(aus / f"{name}_1m.tif", "w", driver="GTiff", width=b, height=h, count=1,
                       dtype="float32", crs=cfg["crs"], transform=trans, nodata=np.nan,
                       tiled=True, compress="deflate", predictor=3) as z:
        z.write(np.round(ergebnis, 2), 1)
    print(f"   {np.nanmin(ergebnis):.0f} bis {np.nanmax(ergebnis):.0f} m, {fehlt:.1%} Lücken")


def luftbild(cfg, ziel, bbox):
    print("3/3 Luftbild")
    q, k = cfg["quellen"], cfg["kachel_m"]
    px = round(k / cfg["luftbild_aufloesung_m"])
    aus = ziel / "luftbild"
    aus.mkdir(parents=True, exist_ok=True)
    spalten, zeilen = int((bbox[2] - bbox[0]) / k), int((bbox[3] - bbox[1]) / k)
    for r in range(zeilen):
        for s in range(spalten):
            w, n = bbox[0] + s * k, bbox[3] - r * k
            # WMS 1.1.1: Achsfolge ist hier immer Ost,Nord. Bei 1.3.0 wäre sie für EPSG:31254 vertauscht.
            url = (f"{q['luftbild_wms']}&service=WMS&version=1.1.1&request=GetMap&layers={q['luftbild_layer']}"
                   f"&styles=&srs={cfg['crs']}&bbox={w},{n-k},{w+k},{n}&width={px}&height={px}&format=image/jpeg")
            antwort = hole(url)
            if not antwort.headers.get("content-type", "").startswith("image/"):
                raise SystemExit("WMS lieferte kein Bild:\n" + antwort.text[:600])
            bild = Image.open(io.BytesIO(antwort.content)).convert("RGB")
            if bild.size != (px, px):
                raise SystemExit(f"WMS lieferte {bild.size} statt {px}x{px} Pixel.")
            bild.save(aus / f"{r:02d}_{s:02d}.jpg", quality=85)
            time.sleep(0.3)  # Landesserver schonen
        print(f"  Reihe {r+1}/{zeilen}")
    if all(np.ptp(np.asarray(Image.open(p).resize((16, 16)))) < 4 for p in aus.glob("*.jpg")):
        raise SystemExit("Alle Luftbildkacheln sind einfarbig - Layername prüfen.")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--config", default="config.json")
    a.add_argument("--ziel", default="data", type=Path)
    a.add_argument("--cache", default="cache", type=Path)
    a = a.parse_args()
    cfg = json.loads(Path(a.config).read_text("utf-8"))
    a.cache.mkdir(parents=True, exist_ok=True)
    bbox = kataster(cfg, a.ziel, a.cache)
    print("2/3 Höhen")
    hoehen(cfg, a.ziel, bbox, "dgm", cfg["quellen"]["dgm"])
    hoehen(cfg, a.ziel, bbox, "dom", cfg["quellen"]["dom"])
    shutil.rmtree(a.ziel / "luftbild", ignore_errors=True)
    luftbild(cfg, a.ziel, bbox)
    # Zuletzt geschrieben: Diese Datei zeigt an, dass der Datensatz vollständig ist.
    (a.ziel / "stand.json").write_text(json.dumps(
        {"bbox": bbox, "crs": cfg["crs"], "geladen_am": time.strftime("%Y-%m-%d"), "quellen": cfg["quellen"]},
        indent=2, ensure_ascii=False), "utf-8")
    print("Fertig.")


if __name__ == "__main__":
    main()
