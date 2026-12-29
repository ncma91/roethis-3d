"""Kleinteile: Autos, Zäune, Hecken, Mauern, Weinreben, Pools, Straßenmöbel und Stromleitungen."""
import json, zlib
from pathlib import Path

import numpy as np
import shapely
import shapely.ops
from pyproj import Transformer
from shapely.geometry import LineString, Point, Polygon

FAHRBAR = {"residential", "secondary", "tertiary", "primary", "unclassified", "living_street"}


def linien(geom):
    return [g for g in shapely.get_parts(geom) if g.geom_type == "LineString" and g.length > .5]


def streu(*w):
    """Fester Zufallswert 0..1 je Ort, damit jeder Bau gleich ausfällt."""
    return zlib.crc32(repr([round(float(v), 1) for v in w]).encode()) / 2**32


def reihen(poly, bild, bbox, g):
    """Rebzeilen: Richtung, Abstand und Lage aus dem Streifenmuster im Luftbild."""
    w, s, o, n = poly.bounds
    nx, ny = int((o - w) / g), int((n - s) / g)
    if poly.area < 150 or min(nx, ny) < 20:
        return []
    x, y = np.meshgrid(w + (np.arange(nx) + .5) * g, n - (np.arange(ny) + .5) * g)
    drin = shapely.contains_xy(poly.buffer(-1), x, y)
    x, y = x[drin], y[drin]
    z = np.clip(((bbox[3] - y) / g).astype(int), 0, bild.shape[0] - 1)
    sp = np.clip(((x - bbox[0]) / g).astype(int), 0, bild.shape[1] - 1)
    f = bild[z, sp].astype("float32")
    if len(f) < 500:
        return []
    wert = -f.mean(1) + 1.5 * (f[:, 1] - f[:, 0])  # Laub: dunkel und grün
    mx, my, dx = x.mean(), y.mean(), .25
    best = (0, None)
    for grad in range(0, 180, 2):
        a = np.radians(grad)
        d = -(x - mx) * np.sin(a) + (y - my) * np.cos(a)
        i = ((d - d.min()) / dx).astype(int)
        zahl = np.bincount(i)
        profil = np.bincount(i, wert) / np.maximum(zahl, 1)
        ok = zahl > zahl.max() * .15
        if ok.sum() < 24:
            continue
        p = np.where(ok, profil, profil[ok].mean())
        k = np.ones(17) / 17
        p = (p - np.convolve(np.pad(p, 8, mode="edge"), k, "valid")) * ok
        spek = np.abs(np.fft.rfft(p, 2048)) / np.sqrt(ok.sum())
        freq = np.fft.rfftfreq(2048, dx)
        band = (freq > 1 / 3.4) & (freq < 1 / 1.4)
        j = np.flatnonzero(band)[spek[band].argmax()]
        if spek[j] > best[0]:
            phase = np.angle(np.fft.rfft(p, 2048)[j])
            best = (spek[j], (a, 1 / freq[j], d.min() + dx / 2 - phase / (2 * np.pi * freq[j])))
    if best[1] is None or best[0] < 12:
        return []
    a, abstand, start = best[1]
    r, q = np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])
    weite = np.hypot(o - w, n - s)
    aus, innen = [], poly.buffer(-.8)
    for m in range(-int(weite / abstand) - 2, int(weite / abstand) + 2):
        c = np.array([mx, my]) + q * (start + m * abstand)
        aus += [l for l in linien(LineString([c - r * weite, c + r * weite]).intersection(innen)) if l.length > 4]
    return aus


def baue(cfg, daten, bbox, gst, nfl, haus, ndom, bild, g, bruecke):
    """Liefert das Detail-Verzeichnis und eine Fläche, in der erkannte Kleinbäume entfallen."""
    osm = daten / "osm/osm.json"
    elemente = json.loads(osm.read_text("utf-8"))["elemente"] if osm.exists() else []
    nach = Transformer.from_crs(4326, cfg["crs"], always_xy=True)
    rahmen = shapely.box(*bbox)
    haeuser = shapely.STRtree(haus.geometry.values)
    im_haus = lambda p: len(haeuser.query(p, predicate="intersects")) > 0
    ns = nfl["NS"].astype(int)
    hoehe_bei = lambda p: ndom[np.clip((bbox[3] - p[:, 1]).astype(int), 0, ndom.shape[0] - 1),
                               np.clip((p[:, 0] - bbox[0]).astype(int), 0, ndom.shape[1] - 1)]
    lokal = lambda c: np.round(np.asarray(c)[:, :2] - [bbox[0], bbox[1]], 2).tolist()
    zaeune, punkte, pools, leitungen, wege, sperre = [], [], [], [], [], []

    def zaun(art, linie, hoch, echt):
        l = shapely.segmentize(linie.simplify(.1), 4)
        zaeune.append([art, round(float(hoch), 2), int(echt), lokal(l.coords)])

    # --- OpenStreetMap ---
    arten = {"hedge": "hecke", "fence": "holz", "wall": "mauer", "retaining_wall": "mauer", "guard_rail": "planke",
             "city_wall": "mauer", "handrail": "draht"}
    strassen = []
    for e in elemente:
        t = e.get("tags", {})
        if e["type"] == "way":
            c = np.column_stack(nach.transform([p["lon"] for p in e["geometry"]], [p["lat"] for p in e["geometry"]]))
            if len(c) < 2:
                continue
            l = LineString(c)
            if t.get("barrier") in arten:
                art = arten[t["barrier"]]
                if art == "holz" and t.get("fence_type") in ("chain_link", "wire", "metal", "metal_bars", "railing", "barbed_wire", "electric"):
                    art = "draht"
                for s in linien(l.intersection(rahmen)):
                    p = np.array([s.interpolate(d).coords[0] for d in np.arange(0, s.length, 1)])
                    try:
                        hoch = float(str(t.get("height", "")).replace("m", "").replace(",", "."))
                    except ValueError:
                        gemessen = np.median(hoehe_bei(p))
                        hoch = {"hecke": np.clip(gemessen, 1.2, 2.6), "mauer": np.clip(gemessen, .7, 1.4),
                                "planke": .75}.get(art, 1.2)
                    zaun(art, s, np.clip(hoch, .4, 4), True)
                    if art == "hecke":
                        sperre.append(s.buffer(1.3))
            elif t.get("power") in ("line", "minor_line"):
                s = l.intersection(rahmen)
                for q in linien(s):
                    leitungen.append([t["power"] == "line", lokal(q.coords)])
            elif t.get("leisure") == "swimming_pool" and l.is_ring:
                q = Polygon(c)
                if q.is_valid and rahmen.contains(q) and q.area < 1500 and not im_haus(q.centroid):
                    pools.append(lokal(q.exterior.coords))
            elif t.get("highway"):
                if t.get("tunnel") not in (None, "no") or t["highway"] in ("proposed", "elevator"):
                    continue
                wege.append((t["highway"], l))
                if t["highway"] in FAHRBAR and rahmen.intersects(l):
                    strassen.append(l)
        else:
            art = (t.get("highway") or t.get("amenity") or t.get("power") or t.get("man_made") or t.get("historic")
                   or t.get("emergency") or t.get("playground") or t.get("tourism"))
            if art == "fire_hydrant" and t.get("fire_hydrant:type") not in (None, "pillar"):
                continue  # Unterflurhydranten sieht man nicht
            if art == "crossing":
                continue
            x, y = nach.transform(e["lon"], e["lat"])
            if rahmen.contains(Point(x, y)):
                try:
                    richtung = float(t.get("direction", "x"))
                except ValueError:
                    richtung = None
                punkte.append([art, x, y, richtung])
    netz = shapely.STRtree([l for _, l in wege]) if wege else None

    # Bänke, Schilder usw. zum nächsten Weg ausrichten
    fertig = []
    for art, x, y, richtung in punkte:
        if richtung is None:
            richtung = streu(x, y) * 360
            if netz is not None and art != "pole":
                l = wege[netz.nearest(Point(x, y))][1]
                a = l.interpolate(l.project(Point(x, y)))
                if a.distance(Point(x, y)) > .3:
                    richtung = np.degrees(np.arctan2(a.x - x, a.y - y))
                else:
                    b = l.interpolate(l.project(Point(x, y)) + 1)
                    richtung = np.degrees(np.arctan2(b.x - x, b.y - y)) + 90
        fertig.append([art, round(x - bbox[0], 2), round(y - bbox[1], 2), round(richtung % 360)])
    # Masten entlang der Leitungsrichtung drehen
    for f in fertig:
        if f[0] in ("tower", "pole"):
            for _, c in leitungen:
                d = np.hypot(*(np.array(c) - f[1:3]).T)
                i = d.argmin()
                if d[i] < 3:
                    a, b = np.array(c[max(i - 1, 0)]), np.array(c[min(i + 1, len(c) - 1)])
                    f[3] = round(np.degrees(np.arctan2(*(b - a))) % 360)

    # --- Laternen entlang der Ortsstraßen (angenommen) ---
    echte = shapely.MultiPoint([[f[1] + bbox[0], f[2] + bbox[1]] for f in fertig if f[0] == "street_lamp"] or [[0, 0]])
    fahrbahn = shapely.union_all([l.buffer(2.6) for l in strassen]) if strassen else Polygon()
    shapely.prepare(fahrbahn)
    gesetzt = []
    for l in linien(shapely.line_merge(shapely.union_all(strassen))) if strassen else []:
        for nr, d in enumerate(np.arange(18, l.length, 38)):
            a, b = l.interpolate(d), l.interpolate(min(d + .5, l.length))
            v = np.array([b.x - a.x, b.y - a.y]) / max(a.distance(b), 1e-6)
            p = Point(a.x - v[1] * 3.6, a.y + v[0] * 3.6)
            if (not rahmen.contains(p) or fahrbahn.contains(p) or im_haus(p.buffer(.6)) or p.distance(echte) < 30
                    or len(haeuser.query(p.buffer(30), predicate="intersects")) < 2
                    or any(abs(p.x - q[0]) < 22 and abs(p.y - q[1]) < 22 for q in gesetzt[-400:])):
                continue
            gesetzt.append((p.x, p.y))
            fertig.append(["street_lamp", round(p.x - bbox[0], 2), round(p.y - bbox[1], 2),
                           round(np.degrees(np.arctan2(a.x - p.x, a.y - p.y)) % 360)])

    # --- Gartenzäune auf Grundstücksgrenzen (Lage echt, Vorhandensein angenommen) ---
    teile = gst.geometry.make_valid()
    gross = haus.geometry[haus.area > 60]
    baum = shapely.STRtree(gross.representative_point().values)
    bebaut = [p for p in teile if p.geom_type == "Polygon" and p.area < 4000 and len(baum.query(p, predicate="contains"))]
    garten = shapely.union_all(nfl.geometry[ns == 52].make_valid().values)
    grenzen = shapely.line_merge(shapely.union_all([p.boundary for p in bebaut]))
    weg = [haus.geometry.buffer(1.2).union_all()] + [l.buffer(2.0) for _, l in wege if rahmen.intersects(l)] + \
          [LineString(np.array(z[3]) + [bbox[0], bbox[1]]).buffer(2) for z in zaeune]
    grenzen = grenzen.intersection(garten.buffer(.6)).difference(shapely.union_all(weg))
    # an Ecken trennen, damit jede Grundstücksseite eigene Entscheidung und Bauart bekommt
    for l in linien(shapely.line_merge(grenzen)):
        c = np.asarray(l.simplify(.4).coords)
        d = np.diff(c, axis=0)
        w = np.unwrap(np.arctan2(d[:, 1], d[:, 0]))
        ecken = [0, *(np.flatnonzero(np.abs(np.diff(w)) > .6) + 1), len(c) - 1]
        for a, b in zip(ecken[:-1], ecken[1:]):
            s = LineString(c[a:b + 1])
            if s.length < 4:
                continue
            m = s.interpolate(.5, normalized=True)
            z = streu(m.x, m.y)
            if z > .62:
                continue
            # Lücken: wo Hecke/Baum steht oder der Boden befestigt (grau) ist, also bei Einfahrten
            t = np.append(np.arange(0, s.length, 1), s.length)
            p = np.array([s.interpolate(q).coords[0] for q in t])
            zz = np.clip(((bbox[3] - p[:, 1]) / g).astype(int), 1, bild.shape[0] - 2)
            ss = np.clip(((p[:, 0] - bbox[0]) / g).astype(int), 1, bild.shape[1] - 2)
            f = np.mean([bild[zz + i, ss + j].astype("float32") for i in (-1, 0, 1) for j in (-1, 0, 1)], 0)
            grau = (2 * f[:, 1] - f[:, 0] - f[:, 2] < 8) & (f.mean(1) > 95)
            frei = ~grau & (hoehe_bei(p) < 1.1)
            i = 0
            while i < len(p):
                j = i
                while j + 1 < len(p) and frei[j + 1] and frei[i]:
                    j += 1
                if frei[i] and j - i >= 3:
                    art, hoch = (("draht", 1.2) if z < .26 else ("holz", 1.05) if z < .46 else ("mauer", .5) if z < .53 else ("hecke", 1.35))
                    zaun(art, LineString(p[i:j + 1]), hoch, False)
                i = j + 1

    # --- Weinreben ---
    wein = [p for q in nfl.geometry[ns == 53].make_valid() for p in shapely.get_parts(q) if p.geom_type == "Polygon"]
    for e in elemente:
        if e["type"] == "way" and e.get("tags", {}).get("landuse") == "vineyard":
            q = Polygon(np.column_stack(nach.transform([p["lon"] for p in e["geometry"]], [p["lat"] for p in e["geometry"]])))
            if q.is_valid:
                wein.append(q)
    wein = [p for p in shapely.get_parts(shapely.union_all(wein).intersection(rahmen)) if p.geom_type == "Polygon"]
    zeilen = 0
    for q in wein:
        r = reihen(q, bild, bbox, g)
        for l in r:
            zaun("rebe", l, 1.7, True)
        if r:
            sperre.append(q)
            zeilen += len(r)

    # --- Autos ---
    autos, datei = [], daten / "autos/autos.json"
    if datei.exists():
        for x, y, l, b, a, lkw, *farbe, c in json.loads(datei.read_text("utf-8"))["autos"]:
            if rahmen.contains(Point(x, y)) and not im_haus(Point(x, y)):
                autos.append([round(x - bbox[0], 2), round(y - bbox[1], 2), l, b, a, lkw, *farbe])
    # Was auf einer Brücke steht oder fährt, bekommt deren Höhe über dem Gelände mit
    zl, sp = ndom.shape
    def deck(x, y):
        i, j = min(zl - 1, max(0, int(zl - y))), min(sp - 1, max(0, int(x)))
        return round(float(ndom[i, j]), 2) if bruecke[i, j] else 0
    for a in autos:
        d = deck(a[0], a[1])
        if d:
            a.append(d)
    for z in zaeune:
        for q in z[3]:
            d = deck(*q)
            if d:
                q.append(d)
    fertig = [f + [deck(f[1], f[2])] if deck(f[1], f[2]) else f for f in fertig]
    echt = sum(z[2] for z in zaeune)
    print(f"Details: {len(autos)} Autos, {echt} kartierte und {len(zaeune) - echt} angenommene Zaunstücke "
          f"(davon {zeilen} Rebzeilen auf {len(wein)} Flächen), {len(fertig)} Objekte, {len(pools)} Pools, {len(leitungen)} Leitungen")
    return ({"autos": autos, "zaeune": zaeune, "punkte": fertig, "pools": pools, "leitungen": leitungen},
            shapely.union_all(sperre) if sperre else None)
