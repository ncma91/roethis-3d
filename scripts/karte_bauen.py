"""Macht aus data/ die kompakten Dateien für den 3D-Viewer in web/data/.

Aufruf:  python scripts/karte_bauen.py [--config config.json] [--daten data] [--ziel web/data]
"""
import argparse, gzip, json, shutil
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from PIL import Image
from rasterio.features import rasterize
from scipy import ndimage as nd

import bauwerke
import details
import orte
from bildabgleich import Entzerrer, Luftbild, turmspur
from gebaeude import netz, neigungen, teile
from haeuser import baue_haeuser
from vegetation import baeume

GEBAEUDE = 41  # Nutzungscode "Gebäude" laut BEV-Schnittstellenbeschreibung


def schreibe(pfad, daten):
    """Gepackt ablegen; der Viewer entpackt selbst (DecompressionStream)."""
    pfad.with_name(pfad.name + ".gz").write_bytes(gzip.compress(daten, 9, mtime=0))


def lies(pfad):
    with rasterio.open(pfad) as q:
        a, t = q.read(1), q.transform
    loch = np.isnan(a)
    if loch.any():
        a = a[tuple(nd.distance_transform_edt(loch, return_distances=False, return_indices=True))]
    return a, t


def werte(a, bbox, x, y):
    """Bilinear, Rasterwerte liegen in der Zellmitte (1 m)."""
    return nd.map_coordinates(a, [bbox[3] - np.asarray(y) - .5, np.asarray(x) - bbox[0] - .5], order=1, mode="nearest")


def lagekorrektur(ndom, maske, radius=3):
    """Ganzzahliger Versatz (Zeile, Spalte), bei dem Höhenmodell und Katastergebäude am besten decken."""
    if maske.sum() < 500:
        return 0, 0
    h = np.clip(ndom, 0, 8)
    rand = nd.binary_dilation(maske, iterations=4) & ~maske
    def guete(v):
        g = np.roll(h, v, (0, 1))
        return g[maske].mean() - g[rand].mean()
    alle = [(r, s) for r in range(-radius, radius + 1) for s in range(-radius, radius + 1)]
    bester = max(alle, key=guete)
    return bester if guete(bester) > guete((0, 0)) + 0.05 else (0, 0)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="config.json")
    p.add_argument("--daten", default="data", type=Path)
    p.add_argument("--ziel", default="web/data", type=Path)
    p = p.parse_args()
    cfg = json.loads(Path(p.config).read_text("utf-8"))
    bbox = json.loads((p.daten / "stand.json").read_text("utf-8"))["bbox"]
    k, schritt = cfg["kachel_m"], cfg["gelaende_raster_m"]
    spalten, zeilen = int((bbox[2] - bbox[0]) / k), int((bbox[3] - bbox[1]) / k)
    shutil.rmtree(p.ziel, ignore_errors=True)
    p.ziel.mkdir(parents=True)

    dgm, trans = lies(p.daten / "hoehen/dgm_1m.tif")
    dom, _ = lies(p.daten / "hoehen/dom_1m.tif")
    gpkg = p.daten / "kataster/kataster.gpkg"
    gst = gpd.read_file(gpkg, layer="grundstuecke")
    nfl = gpd.read_file(gpkg, layer="nutzung")
    haus = nfl[nfl["NS"].astype(int) == GEBAEUDE].explode(index_parts=False)
    haus = haus[haus.area > 12]
    haus = haus.assign(geometry=haus.geometry.make_valid()).explode(index_parts=False)
    haus = haus[haus.geom_type == "Polygon"].clip(shapely.box(*bbox)).explode(index_parts=False)
    haus = haus[haus.geom_type == "Polygon"]
    maske = rasterize(haus.geometry, out_shape=dgm.shape, transform=trans).astype(bool) if len(haus) \
        else np.zeros(dgm.shape, bool)
    v = lagekorrektur(dom - dgm, maske)
    print(f"Lagekorrektur Höhenmodell: {v[1]} m Ost, {-v[0]} m Nord")
    dgm, dom = np.roll(dgm, v, (0, 1)), np.roll(dom, v, (0, 1))

    # Brücken und Hallen, die im Kataster fehlen, aus Laserscan und Luftbild ergänzen
    luft = Luftbild(p.daten, bbox, k)
    meter = np.vstack([np.hstack([np.asarray(Image.open(p.daten / f"luftbild/{r:02d}_{s:02d}.jpg").convert("RGB").resize((k, k), Image.BOX))
                                  for s in range(spalten)]) for r in range(zeilen)]).astype("float32") / 255
    neigung = neigungen(dom)
    hallen, bruecke, stoer = bauwerke.finde(cfg, p.daten, dgm, dom, neigung, maske, nfl, meter, trans)
    del meter
    if hallen:
        haus = gpd.GeoDataFrame(pd.concat([haus, gpd.GeoDataFrame({"NS": 41}, index=range(len(hallen)), geometry=hallen, crs=haus.crs)],
                                          ignore_index=True), crs=haus.crs)
        maske |= rasterize(hallen, out_shape=dgm.shape, transform=trans).astype(bool)
    print(f"Ergänzt: {len(hallen)} Gebäude ohne Katastereintrag, {bruecke.sum()} m² Brücken")

    # Gelände
    e = np.arange(bbox[0], bbox[2] + 1, schritt)
    n = np.arange(bbox[3], bbox[1] - 1, -schritt)
    gitter = werte(dgm, bbox, *np.meshgrid(e, n))
    zmin = float(np.floor(gitter.min() - 5))
    zskala = float((max(dom.max(), gitter.max()) + 5 - zmin) / 65535)
    q = lambda z: np.clip(np.round((z - zmin) / zskala), 0, 65535).astype("<u2")
    schreibe(p.ziel / "gelaende.bin", q(gitter).tobytes())

    # Gebäude, Dachdreiecke nach Luftbildkachel sortiert
    ost, nord, rest = neigung
    formen = haus.geometry.reset_index(drop=True)
    suche = shapely.STRtree(formen.values)
    boden = lambda x, y: werte(dgm, bbox, x, y)

    def kacheln(form, versatz):
        w, u, o, n = shapely.bounds(form) + np.tile(versatz, 2)
        s0, s1 = int((w - bbox[0]) // k), int((o - bbox[0]) // k)
        r0, r1 = int((bbox[3] - n) // k), int((bbox[3] - u) // k)
        if (s0, r0) == (s1, r1):
            return [form]
        return [t for r in range(r0, r1 + 1) for s in range(s0, s1 + 1) for t in teile(form.intersection(shapely.box(
            bbox[0] + s * k - versatz[0], bbox[3] - (r + 1) * k - versatz[1],
            bbox[0] + (s + 1) * k - versatz[0], bbox[3] - r * k - versatz[1])))]

    kirche = {int(i) for q in orte.kirchen(cfg, p.daten) for i in suche.query(q.buffer(2), predicate="intersects")}
    kirche |= {int(j) for i in kirche for j in suche.query(formen[i].buffer(.4), predicate="intersects")}  # angebauter Turm
    haeuser, kippen = baue_haeuser(formen, suche, dom, (ost, nord, rest), boden, bbox, luft, cfg.get("tuerme", []))
    eimer, waende, gebaut, abweichung = {}, [], 0, []
    for nr, h in haeuser.items():
        modell = netz(h, kacheln)
        if modell is None:
            continue
        gebaut += 1
        tri, wand, fehler = modell
        abweichung.append(fehler)
        waende.append(np.column_stack([wand, np.full(len(wand), gebaut), np.full(len(wand), 1e6 if nr in kirche else formen[nr].area)]))
        m = tri.mean(1)
        ks = np.clip(((m[:, 0] - bbox[0]) // k).astype(int), 0, spalten - 1)
        kr = np.clip(((bbox[3] - m[:, 1]) // k).astype(int), 0, zeilen - 1)
        for schl in set(zip(kr.tolist(), ks.tolist())):
            eimer.setdefault(schl, []).append(tri[(kr == schl[0]) & (ks == schl[1])])
    # Brückendecks: Oberseite wie Dächer mit Luftbild, Ränder als Betonkante
    dtri, drand = bauwerke.decks(bruecke, dom, trans, kacheln)
    if len(dtri):
        m = dtri.mean(1)
        ks = np.clip(((m[:, 0] - bbox[0]) // k).astype(int), 0, spalten - 1)
        kr = np.clip(((bbox[3] - m[:, 1]) // k).astype(int), 0, zeilen - 1)
        for schl in set(zip(kr.tolist(), ks.tolist())):
            eimer.setdefault(schl, []).append(dtri[(kr == schl[0]) & (ks == schl[1])])
        waende.append(np.column_stack([drand, np.zeros(len(drand)), np.zeros(len(drand))]))
    blob, verz = bytearray(), {}
    for (r, s), liste in eimer.items():
        t = np.concatenate(liste).reshape(-1, 3) - [bbox[0], bbox[1], zmin]
        verz[f"{r}_{s}"] = [len(blob), len(t)]
        blob += t.astype("<f4").tobytes()
    schreibe(p.ziel / "daecher.bin", bytes(blob))
    wa = np.vstack(waende) if waende else np.zeros((0, 14))
    wa[:, [0, 2]] -= bbox[0]; wa[:, [1, 3]] -= bbox[1]; wa[:, 4:9] -= zmin
    schreibe(p.ziel / "waende.bin", wa.astype("<f4").tobytes())
    if abweichung:
        print(f"Dächer: mittlere Abweichung zum Laserscan {np.median(abweichung)*100:.0f} cm")

    # Luftbild entzerren (Dächer an ihre wahre Lage) und ablegen: nah, fern (Vorschau), fein (10 cm im Ort)
    tuerme = cfg.get("tuerme", [])
    if haeuser:
        nr = list(haeuser)
        mitten = np.array([[formen[i].centroid.x, formen[i].centroid.y] for i in nr])
        for t in tuerme:
            t["bildspur"] = turmspur(t, kippen[nr[np.hypot(*(mitten - [t["ost"], t["nord"]]).T).argmin()]])
    entzerre = Entzerrer(haeuser, kippen, tuerme if haeuser else [], boden)

    def kachelbild(r, s, seite, px, fein, rand=8):
        g = seite / px
        w, n = bbox[0] + s * seite, bbox[3] - r * seite
        q = int(round(rand / g))
        bild, qw, qn, _ = luft.ausschnitt(w - q * g + g / 4, n - seite - q * g + g / 4, w + seite + q * g - g / 4, n + q * g - g / 4, fein)
        bild = entzerre(bild, qw, qn, g)[q:q + px, q:q + px]
        return Image.fromarray(bild[..., ::-1])

    klein, uebersicht = 512, np.zeros((zeilen * k, spalten * k, 3), "uint8")
    for r in range(zeilen):
        for s in range(spalten):
            bild = kachelbild(r, s, k, luft.grob[1], False)
            bild.save(p.ziel / f"nah_{r}_{s}.jpg", quality=85)
            bild.resize((klein, klein), Image.LANCZOS).save(p.ziel / f"fern_{r}_{s}.jpg", quality=80)
            uebersicht[r*k:(r+1)*k, s*k:(s+1)*k] = np.asarray(bild.resize((k, k), Image.BOX))
    fein = None
    if luft.fein:
        fein = {"kachel": luft.fein[0], "px": luft.fein[1], "kacheln": sorted(luft.da)}
        for r, s in fein["kacheln"]:
            kachelbild(r, s, *luft.fein, True).save(p.ziel / f"fein_{r}_{s}.jpg", quality=84)
    turmliste = [{**{a: b for a, b in t.items() if a != "bildspur"}, "x": t["ost"] - bbox[0], "y": t["nord"] - bbox[1],
                  "z": float(boden(np.array([t["ost"]]), np.array([t["nord"]]))[0]) - zmin} for t in tuerme]

    # Kleinteile; dafür das Luftbild in voller Auflösung
    px = Image.open(p.daten / "luftbild/00_00.jpg").width
    voll = np.zeros((zeilen * px, spalten * px, 3), "uint8")
    for r in range(zeilen):
        for s in range(spalten):
            voll[r*px:(r+1)*px, s*px:(s+1)*px] = np.asarray(Image.open(p.daten / f"luftbild/{r:02d}_{s:02d}.jpg").convert("RGB"))
    dinge, ohne_baeume = details.baue(cfg, p.daten, bbox, gst, nfl, haus, dom - dgm, voll, k / px, bruecke)
    del voll
    ortsdaten, adressen = orte.baue(cfg, p.daten, bbox)
    schreibe(p.ziel / "orte.json", json.dumps(ortsdaten, separators=(",", ":"), ensure_ascii=False).encode())
    schreibe(p.ziel / "adressen.json", json.dumps(adressen, separators=(",", ":"), ensure_ascii=False).encode())
    schreibe(p.ziel / "details.json", json.dumps(dinge, separators=(",", ":")).encode())

    # Bäume, 12 Byte je Baum: x y z Höhe (uint16), Radius+Art R G B (uint8)
    r, s, hoehe, radius, farbe, art = baeume(dom - dgm, maske | stoer | nd.binary_dilation(bruecke, iterations=2), uebersicht / np.float32(255))
    if ohne_baeume is not None:  # Hecken und Reben haben eigene Modelle
        shapely.prepare(ohne_baeume)
        weg = (hoehe < 3.5) & shapely.contains_xy(ohne_baeume, bbox[0] + s + .5, bbox[3] - r - .5)
        r, s, hoehe, radius, farbe, art = (v[~weg] for v in (r, s, hoehe, radius, farbe, art))
    b = np.zeros(len(r), dtype=[("p", "<u2", 4), ("c", "u1", 4)])
    b["p"][:, 0] = (s + .5) * 65535 / (bbox[2] - bbox[0])
    b["p"][:, 1] = (dgm.shape[0] - r - .5) * 65535 / (bbox[3] - bbox[1])
    b["p"][:, 2] = q(dgm[r, s])
    b["p"][:, 3] = np.clip(hoehe * 100, 0, 65535)
    b["c"][:, 0] = np.clip(radius / .06, 1, 127).astype("u1") * 2 + art
    b["c"][:, 1:] = np.clip(farbe * 255, 0, 255)
    schreibe(p.ziel / "baeume.bin", b.tobytes())
    print(f"davon Nadelbäume geschätzt: {art.mean():.0%}")

    # Grundstücke (nur Grenze und Nummer, keine Eigentümerdaten)
    ausschnitt = gst.assign(m2=gst.area.round().astype(int), geometry=gst.geometry.make_valid())
    ausschnitt = ausschnitt.clip(shapely.box(*bbox)).explode(index_parts=False)
    ausschnitt = ausschnitt[ausschnitt.geom_type == "Polygon"]
    liste = [[str(z.KG).zfill(5), str(z.GNR), z.m2,
              [np.round(np.asarray(ring.coords)[:, :2] - [bbox[0], bbox[1]], 2).tolist()
               for ring in [z.geometry.exterior, *z.geometry.interiors]]] for z in ausschnitt.itertuples()]
    schreibe(p.ziel / "grundstuecke.json", json.dumps(liste, separators=(",", ":")).encode())

    ort = gst[gst["KG"].astype(str).str.zfill(5) == cfg["kg_nummer"]].union_all()
    mitte = ort.centroid
    wohn = haus[haus.within(ort)] if len(haus) else haus
    if len(wohn):  # Blick auf den Ortskern statt auf den Flächenschwerpunkt
        mitte = shapely.Point(np.median(wohn.centroid.x), np.median(wohn.centroid.y))
    (p.ziel / "karte.json").write_text(json.dumps({
        "ort": cfg["ort"], "kg": cfg["kg_nummer"], "bbox": bbox, "kachel": k, "spalten": spalten, "zeilen": zeilen,
        "schritt": schritt, "fein": fein, "tuerme": turmliste, "zmin": zmin, "zskala": zskala, "daecher": verz,
        "mitte": [mitte.x - bbox[0], mitte.y - bbox[1]], "namensnennung": cfg["namensnennung"]},
        ensure_ascii=False), "utf-8")
    mb = sum(f.stat().st_size for f in p.ziel.iterdir()) / 1e6
    print(f"{gebaut} von {len(haus)} Gebäuden, {len(b)} Bäume, {len(liste)} Grundstücke, {mb:.0f} MB")


if __name__ == "__main__":
    main()
