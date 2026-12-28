"""Macht aus data/ die kompakten Dateien für den 3D-Viewer in web/data/.

Aufruf:  python scripts/karte_bauen.py [--config config.json] [--daten data] [--ziel web/data]
"""
import argparse, gzip, json, shutil
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import shapely
from PIL import Image
from rasterio.features import rasterize
from scipy import ndimage as nd
from scipy.spatial import Delaunay, QhullError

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


def gebaeude_netz(poly, dom, dgm, bbox):
    """Dachfläche aus dem Oberflächenmodell plus senkrechte Wände auf der Katasterlinie."""
    poly = shapely.segmentize(shapely.geometry.polygon.orient(poly.simplify(0.1)), 1.5)
    ringe = [np.asarray(r.coords)[:-1] for r in [poly.exterior, *poly.interiors]]
    rand = np.vstack(ringe)
    w, s, o, n = poly.bounds
    gx, gy = np.meshgrid(np.arange(np.floor(w) + .5, o), np.arange(np.floor(s) + .5, n))
    gx, gy = gx.ravel(), gy.ravel()
    kern = shapely.contains_xy(poly.buffer(-0.8), gx, gy)
    innen = np.column_stack([gx[kern], gy[kern]])
    if len(innen) < 3:
        return None
    boden = werte(dgm, bbox, rand[:, 0], rand[:, 1])
    dach = werte(dom, bbox, innen[:, 0], innen[:, 1])
    if np.median(dach) - np.median(boden) < 1.8:
        return None  # im Laserscan (noch) nicht vorhanden oder abgerissen
    # Ausreißer (Kamin, überhängender Baum) kappen; Traufe vom nächsten Dachpunkt übernehmen
    dach = np.clip(dach, boden.min() + 1.8, np.percentile(dach, 98) + .3)
    naechst = np.argmin(((rand[:, None] - innen[None]) ** 2).sum(2), 1) if len(innen) < 4000 else \
        shapely.STRtree(shapely.points(innen)).nearest(shapely.points(rand))
    punkte = np.vstack([rand, innen])
    z = np.concatenate([dach[naechst], dach])
    try:
        tri = Delaunay(punkte - punkte[0]).simplices
    except QhullError:
        return None
    m = punkte[tri].mean(1)
    tri = tri[shapely.contains_xy(poly, m[:, 0], m[:, 1])]
    a, b, c = (punkte[tri[:, i]] for i in range(3))
    kreuz = (b[:, 0]-a[:, 0])*(c[:, 1]-a[:, 1]) - (b[:, 1]-a[:, 1])*(c[:, 0]-a[:, 0])
    tri = tri[np.abs(kreuz) > 1e-6]
    kreuz = kreuz[np.abs(kreuz) > 1e-6]
    tri[kreuz < 0] = tri[kreuz < 0][:, ::-1]
    waende, i0, fuss = [], 0, boden.min() - 1.5
    for ring in ringe:
        for i in range(len(ring)):
            j = (i + 1) % len(ring)
            waende.append((*ring[i], *ring[j], z[i0 + i], z[i0 + j], fuss))
        i0 += len(ring)
    return np.column_stack([punkte, z]), tri, np.array(waende)


def baeume(ndom, dgm, sperre, bbox, kacheln, lies_farbe):
    h = nd.gaussian_filter(np.where(sperre, 0, ndom), 0.8)
    spitze = (h == nd.maximum_filter(h, size=5)) & (h > 3) & (h < 55)
    r, s = np.nonzero(spitze)
    # Einzelne hohe Pixel (Masten, Leitungen) verwerfen: Krone muss flächig sein
    flaeche = nd.uniform_filter((h > 2).astype("float32"), 3)[r, s]
    r, s = r[flaeche > .7], s[flaeche > .7]
    hoehe = ndom[r, s]
    radius = np.clip(hoehe * .17, 1.3, 4.5)
    x, y = bbox[0] + s + .5, bbox[3] - r - .5
    return np.column_stack([x, y, dgm[r, s], hoehe, radius, lies_farbe(r, s)]).astype("float32")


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

    # Gelände
    e = np.arange(bbox[0], bbox[2] + 1, schritt)
    n = np.arange(bbox[3], bbox[1] - 1, -schritt)
    gitter = werte(dgm, bbox, *np.meshgrid(e, n))
    zmin = float(np.floor(gitter.min() - 5))
    zskala = float((max(dom.max(), gitter.max()) + 5 - zmin) / 65535)
    q = lambda z: np.clip(np.round((z - zmin) / zskala), 0, 65535).astype("<u2")
    schreibe(p.ziel / "gelaende.bin", q(gitter).tobytes())

    # Gebäude, Dachdreiecke nach Luftbildkachel sortiert
    eimer = {}
    waende, gebaut = [], 0
    for poly in haus.geometry:
        netz = gebaeude_netz(poly, dom, dgm, bbox)
        if netz is None:
            continue
        gebaut += 1
        pkt, tri, wand = netz
        waende.append(np.column_stack([wand, np.full(len(wand), gebaut)]))
        m = pkt[tri].mean(1)
        ks = np.clip(((m[:, 0] - bbox[0]) // k).astype(int), 0, spalten - 1)
        kr = np.clip(((bbox[3] - m[:, 1]) // k).astype(int), 0, zeilen - 1)
        for schl in set(zip(kr.tolist(), ks.tolist())):
            t = tri[(kr == schl[0]) & (ks == schl[1])]
            nutz, neu = np.unique(t, return_inverse=True)
            pl, tl, offset = eimer.setdefault(schl, [[], [], 0])
            pl.append(pkt[nutz]); tl.append(neu.reshape(-1, 3) + offset)
            eimer[schl][2] += len(nutz)
    blob, verz = bytearray(), {}
    for (r, s), (pl, tl, _) in eimer.items():
        pt, tr = np.vstack(pl), np.vstack(tl).astype("<u4")
        verz[f"{r}_{s}"] = [len(blob), len(pt), len(tr)]
        blob += (pt - [bbox[0], bbox[1], zmin]).astype("<f4").tobytes() + tr.tobytes()
    schreibe(p.ziel / "daecher.bin", bytes(blob))
    wa = np.vstack(waende) if waende else np.zeros((0, 8))
    if len(wa):
        wa[:, [0, 2]] -= bbox[0]; wa[:, [1, 3]] -= bbox[1]; wa[:, 4:7] -= zmin
    schreibe(p.ziel / "waende.bin", wa.astype("<f4").tobytes())

    # Luftbild: volle Auflösung (nah) und kleine Vorschau (fern)
    klein, uebersicht = 512, np.zeros((zeilen * k, spalten * k, 3), "uint8")
    for r in range(zeilen):
        for s in range(spalten):
            quelle = p.daten / f"luftbild/{r:02d}_{s:02d}.jpg"
            shutil.copy(quelle, p.ziel / f"nah_{r}_{s}.jpg")
            bild = Image.open(quelle).convert("RGB")
            bild.resize((klein, klein), Image.LANCZOS).save(p.ziel / f"fern_{r}_{s}.jpg", quality=80)
            uebersicht[r*k:(r+1)*k, s*k:(s+1)*k] = np.asarray(bild.resize((k, k), Image.BOX))

    # Bäume mit Farbe aus dem Luftbild
    weich = np.dstack([nd.uniform_filter(uebersicht[..., i], 5) for i in range(3)])
    farbe = lambda r, s: weich[r, s] / 255
    b = baeume(dom - dgm, dgm, nd.binary_dilation(maske, iterations=2), bbox, None, farbe)
    b[:, 0] -= bbox[0]; b[:, 1] -= bbox[1]; b[:, 2] -= zmin
    schreibe(p.ziel / "baeume.bin", b.astype("<f4").tobytes())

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
        "schritt": schritt, "zmin": zmin, "zskala": zskala, "daecher": verz,
        "mitte": [mitte.x - bbox[0], mitte.y - bbox[1]], "namensnennung": cfg["namensnennung"]},
        ensure_ascii=False), "utf-8")
    mb = sum(f.stat().st_size for f in p.ziel.iterdir()) / 1e6
    print(f"{gebaut} von {len(haus)} Gebäuden, {len(b)} Bäume, {len(liste)} Grundstücke, {mb:.0f} MB")


if __name__ == "__main__":
    main()
