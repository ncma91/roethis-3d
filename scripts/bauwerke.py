"""Erhöhte, glatte Flächen, die im Kataster nicht als Gebäude stehen: Brücken und neue Hallen.

Im Kronenhöhenmodell sehen sie aus wie Bäume. Unterschied: Dächer und Fahrbahnen sind eben, Kronen rau."""
import json

import numpy as np
import shapely
import shapely.affinity
from pyproj import Transformer
from rasterio.features import rasterize, shapes
from scipy import ndimage as nd
from scipy.spatial import Delaunay
from shapely.geometry import LineString, shape
from shapely.geometry.polygon import orient

BREITE = {"motorway": 11, "trunk": 9, "primary": 7, "secondary": 6, "tertiary": 5}


def finde(cfg, daten, dgm, dom, neigung, haus, nfl, farbe, trans):
    """farbe: Luftbild 1 m [h,b,3] in 0..1. Liefert (Hallen-Polygone, Brückenmaske, Störmaske)."""
    ost, nord, rest = neigung
    h = dom - dgm
    raster = lambda g: rasterize(g, out_shape=h.shape, transform=trans).astype(bool) if len(g) else np.zeros(h.shape, bool)
    ns = nfl["NS"].astype(int)
    wald = raster(nfl.geometry[ns.isin([55, 56, 57, 58])])
    strasse = raster(nfl.geometry[ns.isin([92, 95, 96])])
    eben = (rest < .13) & (np.hypot(ost, nord) < .8) & ~nd.binary_dilation(haus, iterations=1)

    # Brücken laut OpenStreetMap
    achsen, datei = [], daten / "osm/osm.json"
    if datei.exists():
        nach = Transformer.from_crs(4326, cfg["crs"], always_xy=True)
        for e in json.loads(datei.read_text("utf-8"))["elemente"]:
            t = e.get("tags", {})
            if e["type"] == "way" and t.get("highway") and t.get("bridge") not in (None, "no"):
                l = LineString(np.column_stack(nach.transform([p["lon"] for p in e["geometry"]], [p["lat"] for p in e["geometry"]])))
                achsen.append(l.buffer(BREITE.get(t["highway"], 3.5), cap_style="flat").union(l.buffer(2)))
    laut_osm = raster(achsen)
    kern = nd.binary_opening((h > 1.6) & eben, np.ones((3, 3)))
    nr, n = nd.label(kern, np.ones((3, 3)))
    if n == 0:
        return [], np.zeros(h.shape, bool), np.zeros(h.shape, bool)
    ids = np.arange(1, n + 1)
    flaeche = nd.sum_labels(kern, nr, ids)
    anteil = lambda m: nd.mean(m.astype("float32"), nr, ids)
    gruen = (farbe[..., 1] - farbe[..., 2] > .02) & (farbe[..., 1] > farbe[..., 0] - .01)
    a_osm, a_str, a_wald, a_gruen = map(anteil, (laut_osm, strasse, wald, gruen))
    ist_bruecke = (flaeche >= 12) & (a_gruen < .45) & ((a_osm > .25) | ((a_str > .4) & (a_gruen < .3) & (flaeche > 60)))
    bruecke = np.isin(nr, ids[ist_bruecke])
    # Deck bis zu den Widerlagern verlängern: überall, wo die Straße eben und noch über dem Gelände ist
    weiter = (h > .35) & (rest < .2) & (laut_osm | strasse | bruecke) & ~haus
    bruecke = nd.binary_propagation(bruecke, mask=weiter, structure=np.ones((3, 3)))
    bruecke = nd.binary_closing(bruecke, np.ones((5, 5))) & ~haus
    bruecke = nd.binary_opening(bruecke, np.ones((3, 3)))

    hallen, stoer = [], np.zeros(h.shape, bool)
    fund = nd.find_objects(nr)
    for i in np.flatnonzero(~ist_bruecke & (flaeche >= 9) & (a_wald < .3)):
        z, s = fund[i]
        z, s = slice(max(z.start - 4, 0), z.stop + 4), slice(max(s.start - 4, 0), s.stop + 4)
        m = nr[z, s] == i + 1
        # ganzer Baukörper: erhöhte Nachbarpixel mitnehmen, Rauigkeit an Kanten und Aufbauten erlauben
        voll = nd.binary_dilation(m, iterations=2) & (h[z, s] > .5 * np.median(h[z, s][m])) & ~haus[z, s] & ~bruecke[z, s]
        voll = nd.binary_fill_holes(nd.binary_closing(np.pad(voll, 3), np.ones((3, 3))))[3:-3, 3:-3] & ~haus[z, s]
        t = trans * trans.translation(s.start, z.start)
        p = [shape(g) for g, v in shapes(voll.astype("uint8"), mask=voll, transform=t) if v]
        if not p:
            continue
        p = max(p, key=lambda q: q.area)
        r = p.minimum_rotated_rectangle
        eckig = p.area / max(r.area, 1)
        if a_gruen[i] > .45 and not (eckig > .82 and p.area > 60 and a_gruen[i] < .75):
            continue  # Baumgruppe
        stoer[z, s] |= nd.binary_dilation(voll, iterations=1)
        if p.area < 45 or np.median(h[z, s][m]) < 2.3:
            continue  # Container, Lkw, Lagergut: keine Bäume, aber auch kein Haus
        p = r if eckig > .84 else p.buffer(1.5, join_style="mitre").buffer(-1.5, join_style="mitre").simplify(1.3)
        p = p.buffer(-.4, join_style="mitre")
        for q in shapely.get_parts(shapely.make_valid(p)):
            if q.geom_type == "Polygon" and q.area > (35 if a_gruen[i] < .25 else 100):
                hallen.append(orient(shapely.Polygon(q.exterior)))
    # Teilflächen, die in einer größeren Halle liegen (Aufbauten, Lichtbänder), weglassen
    hallen.sort(key=lambda q: -q.area)
    gut = []
    for q in hallen:
        ueber = [g for g in gut if g.intersects(q)]
        if ueber:
            rest_ = q.difference(shapely.union_all(ueber))
            if rest_.area < .6 * q.area:
                continue
            q = max(shapely.get_parts(rest_), key=lambda t: t.area)
        if q.geom_type == "Polygon" and q.area > 35:
            gut.append(orient(q))
    return gut, bruecke, stoer


def decks(bruecke, dom, trans, kacheln, dicke=1.1):
    """Brückendecks als Dreiecke [n,3,3] und Randstücke (Format wie Wände, Art 3)."""
    if not bruecke.any():
        return np.zeros((0, 3, 3)), np.zeros((0, 12))
    m = bruecke.astype("float32")
    # Am Rand misst der Laser schon das Gelände darunter: Höhe nur aus dem Inneren nehmen, nach außen fortsetzen
    innen = nd.binary_erosion(bruecke, np.ones((3, 3)), iterations=2)
    nr, n = nd.label(bruecke, np.ones((3, 3)))
    ohne = np.setdiff1d(np.arange(1, n + 1), np.unique(nr[innen]))
    innen |= np.isin(nr, ohne)
    glatt = nd.gaussian_filter(np.where(innen, dom, 0), 1.5) / np.maximum(nd.gaussian_filter(innen.astype("float32"), 1.5), 1e-3)
    w0, n0 = trans.c, trans.f
    def z(p):
        return nd.map_coordinates(glatt, [n0 - p[:, 1] - .5, p[:, 0] - w0 - .5], order=1, mode="nearest")
    # außerhalb der Maske fortsetzen, damit der Rand keine falschen Höhen bekommt
    idx = nd.distance_transform_edt(~innen, return_distances=False, return_indices=True)
    glatt = np.where(innen, glatt, glatt[tuple(idx)])
    tri, rand = [], []
    for g, v in shapes(m.astype("uint8"), mask=bruecke, transform=trans):
        p = shape(g).simplify(1.2)
        if not v or p.area < 15:
            continue
        for teil in shapely.get_parts(shapely.make_valid(p)):
            if teil.geom_type != "Polygon":
                continue
            teil = orient(teil)
            u = np.asarray(teil.centroid.coords[0])
            for f in kacheln(shapely.affinity.translate(teil, *-u), u):
                f = shapely.segmentize(f, 5)
                c = np.vstack([np.asarray(r.coords)[:-1] for r in [f.exterior, *f.interiors]])
                w, s, o, n = f.bounds
                gx, gy = (q.ravel() for q in np.meshgrid(np.arange(w + 2.5, o, 5), np.arange(s + 2.5, n, 5)))
                k = shapely.contains_xy(f.buffer(-1), gx, gy)
                q = np.vstack([c, np.column_stack([gx[k], gy[k]])])
                d = Delaunay(q).simplices
                mitte = q[d].mean(1)
                d = d[shapely.contains_xy(f, mitte[:, 0], mitte[:, 1])]
                a, b, e = (q[d[:, i]] for i in range(3))
                kr = (b[:, 0]-a[:, 0])*(e[:, 1]-a[:, 1]) - (b[:, 1]-a[:, 1])*(e[:, 0]-a[:, 0])
                d = d[np.abs(kr) > 1e-6]
                kr = kr[np.abs(kr) > 1e-6]
                d[kr < 0] = d[kr < 0][:, ::-1]
                q = q + u
                tri.append(np.column_stack([q, z(q) + .06])[d])
            for r in [teil.exterior, *teil.interiors]:
                c = np.asarray(shapely.segmentize(r, 5).coords)
                h = z(c) + .06
                for i in range(len(c) - 1):
                    rand.append([*c[i], *c[i + 1], h[i], h[i + 1], h[i] - dicke, h[i + 1] - dicke, 0, 0, 0, 3])
    return (np.concatenate(tri) if tri else np.zeros((0, 3, 3))), np.array(rand).reshape(-1, 12)
