"""Alle Häuser modellieren: Laserscan als Basis, Luftbildkanten als Verfeinerung."""
import numpy as np
import shapely
import shapely.affinity
from shapely.geometry.polygon import orient

from bildabgleich import Kanten, glaette, guete, kippung, stufe, traufe
from gebaeude import Haus


def baue_haeuser(formen, suche, dom, neigung, boden, bbox, luft, tuerme):
    ost, nord, rest = neigung
    haeuser, orte, ks, gs = {}, [], [], []
    turm = [(t["ost"], t["nord"], t["breite"] / 2 + 2.6) for t in tuerme]
    for nr, poly in enumerate(formen):
        w, u, o, n = poly.bounds
        gx, gy = np.meshgrid(np.arange(np.floor(w) + .5, o), np.arange(np.floor(u) + .5, n))
        gx, gy = gx.ravel(), gy.ravel()
        kern = shapely.contains_xy(poly.buffer(-.7), gx, gy)
        for x, y, r in turm:  # Turm bekommt ein eigenes Modell
            kern &= np.hypot(gx - x, gy - y) > r
        gx, gy = gx[kern], gy[kern]
        z, s = (bbox[3] - gy - .5).astype(int), (gx - bbox[0] - .5).astype(int)
        try:
            h = Haus(poly, np.column_stack([gx, gy]), dom[z, s].astype(float), ost[z, s], nord[z, s], rest[z, s], boden)
            if not h.gut:
                continue
            h.teile_auf(h.umriss)
        except (shapely.errors.GEOSException, np.linalg.LinAlgError) as fehler:
            print(f"  Gebäude {nr} übersprungen: {fehler}")
            continue
        haeuser[nr] = h
    # 1. Durchgang: Kippvektor des Luftbilds
    def kante(nr):
        w, u, o, n = formen[nr].bounds
        return Kanten(luft, w - 6, u - 6, o + 6, n + 6)

    for nr, h in haeuser.items():
        e = kippung(h, kante(nr)) if formen[nr].area > 50 else None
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
    for i, (nr, h) in enumerate(haeuser.items()):
        q = kante(nr)
        nah = baum.query(shapely.Point(orte[i]).buffer(140))
        kand = np.unique(np.round(glatt[nah], 2), axis=0)
        k = glatt[i]
        if len(kand) > 1 and np.ptp(kand, axis=0).max() > .05:
            k = max(kand, key=lambda v: guete(h, q, v) - .25 * np.hypot(*(v - glatt[i])))
        kippen[nr] = k
        dach = traufe(h, q, k, ueber)
        nachbarn = [j for j in suche.query(formen[nr].buffer(2.5)) if j != nr]
        if nachbarn:
            dach = dach.difference(shapely.affinity.translate(shapely.union_all([formen[j] for j in nachbarn]), *-h.u))
            dach = max(shapely.get_parts(dach), key=lambda t: t.area, default=h.umriss)
        if dach.geom_type != "Polygon" or dach.area < 5:
            dach = h.umriss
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
    return haeuser, kippen
