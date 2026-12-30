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
import shapely.affinity
from pyproj import Transformer
from PIL import Image
from rasterio.features import rasterize
from scipy import ndimage as nd

import bauwerke
import details
import kamine
import orte
from bildabgleich import Entzerrer, Luftbild, turmspur
from gebaeude import netz, neigungen, teile
from haeuser import baue_haeuser, neubauten, pruefe, verteile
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


def gradpolynom(crs, bbox):
    """WGS84-Grad -> Kartenmeter als Polynom 2. Grades, damit der Live-Standort im Browser ohne Projektionsbibliothek auskommt."""
    x, y = (q.ravel() for q in np.meshgrid(np.linspace(bbox[0] - 3000, bbox[2] + 3000, 15), np.linspace(bbox[1] - 3000, bbox[3] + 3000, 15)))
    l, b = Transformer.from_crs(crs, 4326, always_xy=True).transform(x, y)
    l0, b0 = round(float(np.mean(l)), 4), round(float(np.mean(b)), 4)
    l, b = l - l0, b - b0
    A = np.column_stack([np.ones_like(l), l, b, l * l, l * b, b * b])
    p = [np.linalg.lstsq(A, v - o, rcond=None)[0] for v, o in ((x, bbox[0]), (y, bbox[1]))]
    return {"l0": l0, "b0": b0, "x": [round(float(v), 4) for v in p[0]], "y": [round(float(v), 4) for v in p[1]]}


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
    g = q(gitter).astype("<i4")  # je Zeile Differenzen: packt sich deutlich besser
    schreibe(p.ziel / "gelaende.bin", np.diff(g, axis=1, prepend=0).astype("<u2").tobytes())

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
    dom_neu, zahl = neubauten(cfg.get("neubauten", []), formen, dom, boden, bbox)
    if zahl:
        print(f"Neubauten mit angenommener Dachform: {zahl}")
        ost, nord, rest = neigungen(dom_neu)
    haeuser, kippen = baue_haeuser(formen, suche, dom_neu, (ost, nord, rest), boden, bbox, luft, cfg.get("tuerme", []))
    # Jedes Dach gegen den Laserscan prüfen; Auffällige stehen mit Koordinaten in dachpruefung.csv
    pruefung = pruefe(haeuser, formen, dom_neu, bbox, tuerme=cfg.get("tuerme", []))
    if len(pruefung):
        schlecht = pruefung[pruefung[:, 4] > .2]
        print(f"Dachprüfung: {len(pruefung)} Dächer, {len(schlecht)} mit mehr als 20 % Fläche über 0,5 m daneben")
        zeilen_ = ["ost;nord;flaeche_m2;mittlere_abweichung_m;anteil_ueber_50cm"] + [
            f"{a:.1f};{b:.1f};{c:.0f};{d:.2f};{e:.2f}" for a, b, c, d, e in schlecht[np.argsort(-schlecht[:, 4])]]
        (p.ziel / "dachpruefung.csv").write_text("\n".join(zeilen_) + "\n")
    schlote = [[*(round(v, 2) for v in (a[0] - bbox[0], a[1] - bbox[1], a[2] - zmin, a[3] - zmin, a[4])), *a[5:8]] for a in kamine.finde(haeuser, formen, kippen, luft)]
    print(f"Kamine im Luftbild erkannt: {len(schlote)}")
    eimer, waende, gebaut, abweichung, reihe = {}, [], 0, [], []
    for nr, h in haeuser.items():
        modell = netz(h, kacheln)
        if modell is None:
            continue
        gebaut += 1
        reihe.append(nr)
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
        verteile(lambda q: kachelbild(*q, *luft.fein, True).save(p.ziel / f"fein_{q[0]}_{q[1]}.jpg", quality=82), fein["kacheln"])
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
    dinge["kamine"] = schlote
    ortsdaten, adressen = orte.baue(cfg, p.daten, bbox)
    schreibe(p.ziel / "orte.json", json.dumps(ortsdaten, separators=(",", ":"), ensure_ascii=False).encode())
    schreibe(p.ziel / "adressen.json", json.dumps(adressen, separators=(",", ":"), ensure_ascii=False).encode())
    schreibe(p.ziel / "details.json", json.dumps(dinge, separators=(",", ":")).encode())

    # Bodenstreifen unter dem Dachvorsprung: das Luftbild zeigt dort Dach. Breite (cm/2) und Farbe des Umfelds je Haus
    saum = np.zeros((gebaut, 4), "uint8")
    for i, nr in enumerate(reihe):
        h = haeuser[nr]
        dach = h.dach if h.dach is not None else h.poly
        l = shapely.affinity.translate(dach, *h.u).buffer(1.6).exterior
        c = np.array([l.interpolate(d).coords[0] for d in np.arange(0, l.length, 1.5)])
        z, s = np.clip((bbox[3] - c[:, 1]).astype(int), 0, dgm.shape[0] - 1), np.clip((c[:, 0] - bbox[0]).astype(int), 0, dgm.shape[1] - 1)
        frei = ~maske[z, s]
        f = np.median(uebersicht[z[frei], s[frei]], 0) if frei.sum() > 3 else np.array([120, 116, 106])
        saum[i, 0] = np.clip((dach.area - h.poly.area) / max(h.poly.length, 1) * 1.1 * 50, 0, 110)
        saum[i, 1:] = f * .55 + np.array([128, 123, 113]) * .4
    schreibe(p.ziel / "saum.bin", saum.tobytes())

    # Bewuchs am Boden (2 m): 0 keiner, 1 Rasen, 2 Wiese, 3 Waldboden
    nutz = np.zeros(dgm.shape, "uint8")
    for wert, codes in ((2, (40, 48, 54, 57, 58, 87, 96)), (1, (52, 53, 72)), (3, (55, 56))):
        geo = nfl.geometry[nfl["NS"].astype(int).isin(codes)]
        if len(geo):
            nutz = np.maximum(nutz, 0) + rasterize(geo, out_shape=dgm.shape, transform=trans, fill=0).astype("uint8") * wert * (nutz == 0)
    f = uebersicht.astype("float32")
    saftig = nd.uniform_filter(2 * f[..., 1] - f[..., 0] - f[..., 2], 3) > 9
    nutz[(nutz < 3) & ~saftig] = 0
    nutz[maske | bruecke | stoer] = 0
    schreibe(p.ziel / "bewuchs.bin", nutz[::2, ::2].tobytes())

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
        "schritt": schritt, "fein": fein, "tuerme": turmliste, "zmin": zmin, "zskala": zskala, "grad": gradpolynom(cfg["crs"], bbox), "daecher": verz,
        "mitte": [mitte.x - bbox[0], mitte.y - bbox[1]], "namensnennung": cfg["namensnennung"]},
        ensure_ascii=False), "utf-8")
    mb = sum(f.stat().st_size for f in p.ziel.iterdir()) / 1e6
    print(f"{gebaut} von {len(haus)} Gebäuden, {len(b)} Bäume, {len(liste)} Grundstücke, {mb:.0f} MB")


if __name__ == "__main__":
    main()
