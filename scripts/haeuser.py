"""Alle Häuser modellieren: Laserscan als Basis, Luftbildkanten als Verfeinerung."""
import multiprocessing
import os

import numpy as np
import shapely
import shapely.affinity
from shapely.geometry.polygon import orient

from bildabgleich import Kanten, glaette, guete, kippung, stufe, traufe
from gebaeude import Haus


def hof(poly, gx, gy, ueber):
    """Innenhöfe, Tiefgaragen, Terrassen: Teile des Katasterumrisses, die laut Scan auf Geländehöhe liegen."""
    tief = ueber < 1.3
    if tief.sum() < 9 or tief.mean() > .85:
        return None
    f = shapely.union_all(shapely.box(gx[tief] - .5, gy[tief] - .5, gx[tief] + .5, gy[tief] + .5))
    f = f.buffer(-1.4).buffer(2.0, join_style="mitre").simplify(.9)  # der Scan verwäscht Hofränder um rund 0,6 m
    weg = []
    for t in shapely.get_parts(f):
        if t.intersection(poly).area < 9:
            continue
        weg.append(t)
    return shapely.union_all(weg) if weg else None


def neubauten(liste, formen, dom, boden, bbox):
    """Häuser, die im Luftbild stehen, im älteren Laserscan aber fehlen: angenommene Dachform in das Höhenmodell setzen."""
    dom = dom.copy()
    if not liste:
        return dom, 0
    baum, n = shapely.STRtree(formen.values), 0
    for ost, nord, form, traufe_ in liste:
        for nr in baum.query(shapely.Point(ost, nord), predicate="intersects"):
            poly = formen[nr]
            w, u, o, no = poly.bounds
            gx, gy = (q.ravel() for q in np.meshgrid(np.arange(np.floor(w) + .5, o), np.arange(np.floor(u) + .5, no)))
            k = shapely.contains_xy(poly.buffer(.8), gx, gy)
            gx, gy = gx[k], gy[k]
            z, s = (bbox[3] - gy).astype(int), (gx - bbox[0]).astype(int)
            p = shapely.points(gx, gy)
            r = np.asarray(poly.minimum_rotated_rectangle.exterior.coords)
            l = np.hypot(*np.diff(r[:3], axis=0).T)
            lang = (0, 2) if l[0] > l[1] else (1, 3)
            rand = shapely.linestrings([r[[i, i + 1]] for i in (lang if form == "sattel" else range(4))])
            hub = 0 if form == "flach" else np.min([shapely.distance(q, p) for q in rand], 0) * .42
            basis = np.median(boden(r[:, 0], r[:, 1]))
            dom[z, s] = basis + traufe_ + hub
            n += 1
    return dom, n


# --- Mehrere Prozesse: Die Häuser sind voneinander unabhängig ---
_teilen = {}


def _lauf(k):
    f, l = _teilen["f"], _teilen["l"]
    return [(i, f(i)) for i in l[k::_teilen["n"]]]


def verteile(f, liste):
    """f auf alle Einträge anwenden; Reihenfolge und Ergebnis unabhängig von der Prozesszahl."""
    n = os.cpu_count() or 1
    _teilen.update(f=f, l=list(liste), n=n * 4)
    if n == 1 or len(_teilen["l"]) < 40:
        return {i: f(i) for i in _teilen["l"]}
    with multiprocessing.get_context("fork").Pool(n) as pool:
        aus = dict(p for t in pool.map(_lauf, range(n * 4), chunksize=1) for p in t)
    return {i: aus[i] for i in _teilen["l"]}


def baue_haeuser(formen, suche, dom, neigung, boden, bbox, luft, tuerme):
    ost, nord, rest = neigung
    haeuser, orte, ks, gs = {}, [], [], []
    turm = [(t["ost"], t["nord"], t["breite"] / 2 + 2.6) for t in tuerme]
    def modell(nr):
        poly = formen[nr]
        w, u, o, n = poly.bounds
        gx, gy = np.meshgrid(np.arange(np.floor(w) + .5, o), np.arange(np.floor(u) + .5, n))
        gx, gy = gx.ravel(), gy.ravel()
        kern = shapely.contains_xy(poly.buffer(-.2), gx, gy)
        for x, y, r in turm:  # Turm bekommt ein eigenes Modell
            kern &= np.hypot(gx - x, gy - y) > r
        gx, gy = gx[kern], gy[kern]
        z, s = (bbox[3] - gy - .5).astype(int), (gx - bbox[0] - .5).astype(int)
        try:
            hoch, nei = dom[z, s].astype(float), [a[z, s] for a in (ost, nord, rest)]
            ueber = hoch - boden(gx, gy)
            if len(ueber) and np.mean(ueber < 1.3) > .6 and (ueber > 1.8).sum() < 60:
                return None  # Garten, Parkplatz oder abgerissen
            loch = hof(poly, gx, gy, ueber)
            h = Haus(poly, np.column_stack([gx, gy]), hoch, *nei, boden)
            if not h.gut:
                return None
            h.hof = None if loch is None else shapely.affinity.translate(loch, *-h.u)
            h.teile_auf(h.umriss)
        except (shapely.errors.GEOSException, np.linalg.LinAlgError) as fehler:
            print(f"  Gebäude {nr} übersprungen: {fehler}")
            return None
        h.boden = None
        return h

    haeuser = {nr: h for nr, h in verteile(modell, range(len(formen))).items() if h}
    for h in haeuser.values():
        h.boden = boden
    # 1. Durchgang: Kippvektor des Luftbilds
    def kante(nr):
        w, u, o, n = formen[nr].bounds
        return Kanten(luft, w - 6, u - 6, o + 6, n + 6)

    kipp = verteile(lambda nr: kippung(haeuser[nr], kante(nr)) if formen[nr].area > 50 else None, haeuser)
    for nr, h in haeuser.items():
        e = kipp[nr]
        c = formen[nr].centroid
        orte.append((c.x, c.y)); ks.append(e[0] if e else (0, 0)); gs.append(e[1] if e else 0)
    orte, ks, gs = np.array(orte).reshape(-1, 2), np.array(ks, float).reshape(-1, 2), np.array(gs, float)
    if len(orte):
        # An den Nahtlinien der Einzelfotos springt der Kippvektor: Dort entscheidet das Haus selbst,
        # welcher Vektor aus der Nachbarschaft am besten zu seinen Kanten passt.
        glatt = glaette(orte, ks, gs)
        baum = shapely.STRtree(shapely.points(orte))
    ueber = lambda x, y: dom[np.clip((bbox[3] - y).astype(int), 0, dom.shape[0] - 1),
                             np.clip((x - bbox[0]).astype(int), 0, dom.shape[1] - 1)] - boden(x, y)
    kippen = {}
    # 2. Durchgang: Traufkanten und Stufen aus dem Bild
    platz = {nr: i for i, nr in enumerate(haeuser)}

    def fertig(nr):
        h, i = haeuser[nr], platz[nr]
        q = kante(nr)
        nah = baum.query(shapely.Point(orte[i]).buffer(140))
        kand = np.unique(np.round(glatt[nah], 2), axis=0)
        k = glatt[i]
        if len(kand) > 1 and np.ptp(kand, axis=0).max() > .05:
            k = max(kand, key=lambda v: guete(h, q, v) - .25 * np.hypot(*(v - glatt[i])))
        dach = traufe(h, q, k, ueber)
        nachbarn = [j for j in suche.query(formen[nr].buffer(2.5)) if j != nr]
        if nachbarn:
            dach = dach.difference(shapely.affinity.translate(shapely.union_all([formen[j] for j in nachbarn]), *-h.u))
            dach = max(shapely.get_parts(dach), key=lambda t: t.area, default=h.umriss)
        if dach.geom_type != "Polygon" or dach.area < 5:
            dach = h.umriss
        if h.hof is not None:
            rest_ = [q for q in (max(shapely.get_parts(g.difference(h.hof)), key=lambda t: t.area, default=None) for g in (dach, h.poly))]
            if all(q is not None and q.geom_type == "Polygon" and q.area > 20 for q in rest_):
                dach, h.poly = rest_
        # Dach reicht weit über den Katasterumriss: Gebäude ist größer als kartiert, Wände mitziehen
        if dach.area > 1.25 * h.umriss.area and formen[nr].area > 45:
            weit = dach.buffer(-(.6 if h.steil else .15), join_style="mitre").union(h.poly)
            h.poly = orient(max(shapely.get_parts(weit), key=lambda t: t.area))
        # Wände nur, wo auch Dach ist (Pfeiler und schmale Vorsprünge entfallen)
        wand = max((t for t in shapely.get_parts(h.poly.intersection(dach.buffer(-.02))) if t.geom_type == "Polygon"),
                   key=lambda t: t.area, default=None)
        if wand is not None and wand.area > 4:
            h.poly = orient(wand)
        else:
            dach = h.poly
        try:
            h.teile_auf(dach, stufe(h, q, k))
        except shapely.errors.GEOSException:
            h.teile_auf(h.umriss)
        h.boden = None
        return h, k

    for nr, (h, k) in verteile(fertig, haeuser).items():
        h.boden = boden
        haeuser[nr], kippen[nr] = h, k
    return haeuser, kippen


def pruefe(haeuser, formen, dom, bbox, tuerme=()):
    """Je Haus [Ost, Nord, Fläche, mittlere Abweichung, Anteil der Dachfläche mit über 0,5 m Abweichung zum Scan]."""
    aus = []
    for nr, h in haeuser.items():
        w, u, o, n = formen[nr].bounds
        gx, gy = (q.ravel() for q in np.meshgrid(np.arange(np.floor(w) + .5, o), np.arange(np.floor(u) + .5, n)))
        k = shapely.contains_xy(formen[nr].buffer(-1), gx, gy)
        for t in tuerme:
            k &= np.hypot(gx - t["ost"], gy - t["nord"]) > t["breite"] / 2 + 2.6
        p = np.column_stack([gx[k], gy[k]]) - h.u
        z = dom[(bbox[3] - gy[k]).astype(int), (gx[k] - bbox[0]).astype(int)]
        m = np.full(len(p), np.nan)
        for i, f in h.flaechen:
            d = shapely.intersects_xy(f, p[:, 0], p[:, 1])
            m[d] = h.hoehe(i, p[d])
        e = np.abs(m - z)[np.isfinite(m)]
        if len(e) >= 4:
            c = formen[nr].centroid
            aus.append((c.x, c.y, formen[nr].area, e.mean(), (e > .5).mean()))
    return np.array(aus).reshape(-1, 5)
