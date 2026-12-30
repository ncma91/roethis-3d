"""Leitet aus Grundriss (Kataster) und Oberflächenmodell (1 m) saubere Hausmodelle ab.

Ablauf je Haus: ebene Dachflächen im Laserscan suchen, an First-, Kehl- und Stufenlinien
schneiden, mit Dachvorsprung versehen und Wände bis unter die Dachfläche ziehen.
"""
import numpy as np
import shapely
import shapely.affinity
from scipy import ndimage as nd
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Polygon
from shapely.geometry.polygon import orient

import dachform

TOLERANZ = 0.3      # m Abstand, bis zu dem ein Laserpunkt zur Dachebene zählt
MAX_FLAECHEN = 20
BLENDE = 0.22       # m sichtbare Dachstärke


def neigungen(dom):
    """Lokale Ebene je Rasterzelle (3x3, kleinste Quadrate): Steigung Ost, Steigung Nord, Restfehler."""
    k = np.array([[-1, 0, 1]] * 3) / 6
    ost, nord = nd.correlate(dom, k), nd.correlate(dom, -k.T)
    mittel = nd.uniform_filter(dom, 3)
    var = nd.uniform_filter((dom - mittel) ** 2, 3) - (ost ** 2 + nord ** 2) * 2 / 3
    return ost, nord, np.sqrt(np.maximum(var, 0))


def dachebenen(xy, z, go, gn, rest):
    """Sucht nacheinander die Ebene mit den meisten passenden Punkten. Liefert Ebenen (a,b,c) und Zuordnung."""
    n = len(xy)
    frei, zuordnung, ebenen = np.ones(n, bool), np.full(n, -1), []
    gut = (rest < .18) & (np.hypot(go, gn) < 2.0)
    minimum = max(5, min(.02 * n, 10))
    while frei.sum() >= minimum and len(ebenen) < MAX_FLAECHEN:
        kand = np.flatnonzero(frei & gut)
        if len(kand) < 3:
            break
        kand = kand[np.linspace(0, len(kand) - 1, min(len(kand), 120)).astype(int)]
        f = np.flatnonzero(frei)
        zk = z[kand] + go[kand] * (xy[f, 0][:, None] - xy[kand, 0]) + gn[kand] * (xy[f, 1][:, None] - xy[kand, 1])
        passt = np.abs(zk - z[f][:, None]) < TOLERANZ
        b = passt.sum(0).argmax()
        treffer = f[passt[:, b]]
        if len(treffer) < minimum:
            break
        for _ in range(3):
            A = np.column_stack([xy[treffer], np.ones(len(treffer))])
            e = np.linalg.lstsq(A, z[treffer], rcond=None)[0]
            neu = f[np.abs(xy[f] @ e[:2] + e[2] - z[f]) < TOLERANZ]
            if len(neu) < 3:
                break
            treffer = neu
        if np.hypot(e[0], e[1]) < .07:  # praktisch flach
            e = np.array([0, 0, np.median(z[treffer])])
        zuordnung[treffer] = len(ebenen)
        frei[treffer] = False
        ebenen.append(e)
    return np.array(ebenen), zuordnung


def teile(geom):
    return [g for g in shapely.get_parts(geom, return_index=False) if g.geom_type == "Polygon" and g.area > .02]


class Haus:
    """Dachebenen eines Gebäudes samt Aufteilung; Koordinaten lokal um .u"""

    def __init__(self, poly, xy, z, go, gn, rest, boden):
        self.gut = False
        poly = orient(poly.simplify(.15))
        if len(xy) < 5:
            return
        ring = np.asarray(poly.exterior.coords)[:-1]
        self.boden = boden
        self.basis = basis = float(np.median(boden(ring[:, 0], ring[:, 1])))
        ok = z > basis + 1.6
        if ok.sum() < 5 or (np.median(z) - basis < 1.8 and ok.sum() < max(40, .12 * len(z))):
            return  # im Laserscan (noch) nicht vorhanden oder abgerissen
        # Der Scan ist an Dachrändern verwaschen: Punkte dort zählen weniger
        self.u = u = xy.mean(0)
        self.poly = poly = shapely.affinity.translate(poly, *-u)
        xy = xy - u
        innen = shapely.distance(shapely.points(xy), poly.exterior)
        gewicht = np.clip((innen - .4) / 1.2, .08, 1)
        if (gewicht > .6).sum() < 10:
            gewicht = np.maximum(gewicht, .35)
        tief = z < basis + 1.4  # Innenhof, abgerissener oder neuerer Teil: keine Dachfläche daraus ableiten
        gewicht[tief] *= .02
        # Höhensprünge erscheinen im 1-m-Raster als steile Rampe: nur werten, wenn das ganze Dach so steil ist
        rampe = np.hypot(go, gn) > 1.1
        if rampe[innen > 1.3].mean() < .4 if (innen > 1.3).any() else False:
            gewicht[rampe] *= .12
        else:
            rampe[:] = False
        k = np.flatnonzero((innen > 1.3) & ~tief & ~rampe)
        if len(k) < 14:
            k = np.flatnonzero(~tief)
        start, _ = dachebenen(xy[k], z[k], go[k], gn[k], rest[k])
        start = [*start, np.array([0, 0, np.median(z[k])])]
        ebenen, zu, self.linien = dachform.suche(xy, z, gewicht, np.array(start), poly)
        self.ebenen, self.zu, self.xy, self.z = ebenen, zu, xy, z
        self.unten, self.oben = basis + 1.8, float(np.percentile(z, 99)) + .8
        e = self.ebenen
        self.steil = np.average(np.hypot(e[:, 0], e[:, 1]), weights=np.bincount(zu, minlength=len(e))) > .15
        # Dachumriss ohne Pfeiler, Nischen und Erker: Das Dach geht über solche Kleinformen hinweg
        glatt = poly
        if poly.area > 45:
            zu_ = poly.buffer(.9, join_style="mitre").buffer(-1.8, join_style="mitre").buffer(.9, join_style="mitre")
            t = teile(zu_)
            if t and abs(max(t, key=lambda q: q.area).area - poly.area) < .15 * poly.area:
                glatt = orient(max(t, key=lambda q: q.area).simplify(.25))
        self.umriss = glatt
        self.dach = None
        self.gut = True

    def hoehe(self, i, p):
        e = self.ebenen[i]
        return np.clip(p[:, 0] * e[0] + p[:, 1] * e[1] + e[2], self.unten, self.oben)

    def teile_auf(self, dach, stufen=None):
        """Zerlegt den Dachumriss an First-, Kehl- und Stufenlinien in ebene Flächen."""
        self.dach = dach
        weite = 2 * np.hypot(*np.ptp(np.asarray(dach.exterior.coords), axis=0)) + 5
        linien = []
        for nx, ny, d, st in self.linien if len(self.ebenen) > 1 else []:
            p, r = np.array([nx, ny]) * -d, np.array([-ny, nx])
            l = LineString([p - r * weite, p + r * weite])
            if st and stufen:
                q = np.abs(self.xy @ [nx, ny] + d) < 1.2
                hoch = np.unique(self.zu[q]) if q.any() else [0]
                l = stufen(l, hoch[0], hoch[-1])
            linien.append(l)
        if not linien:
            self.flaechen = [(int(np.bincount(self.zu).argmax()), dach)]
            return
        baum, je = cKDTree(self.xy), {}
        for c in teile(shapely.polygonize([shapely.unary_union([dach.boundary, *linien])])):
            if not dach.contains(c.representative_point()):
                continue
            drin = shapely.contains_xy(c, self.xy[:, 0], self.xy[:, 1])
            i = np.bincount(self.zu[drin]).argmax() if drin.sum() >= 2 else self.zu[baum.query(c.centroid.coords[0])[1]]
            je.setdefault(int(i), []).append(c)
        self.flaechen = [(i, t) for i, l in je.items() for t in teile(shapely.unary_union(l))]

    def innenkanten(self):
        """Firste, Kehlen und Stufen als (a, b, Höhe a, Höhe b, Sprung)."""
        aus = []
        for k, (i, f) in enumerate(self.flaechen):
            for j, h in self.flaechen[k + 1:]:
                if i != j:
                    for s in strecken(shapely.line_merge(shapely.intersection(f.boundary, h.boundary))):
                        for a, b in zip(s[:-1], s[1:]):
                            p = np.array([a, b]); z1, z2 = self.hoehe(i, p), self.hoehe(j, p)
                            aus.append((a, b, z1, z2))
        return aus

    def traufhoehe(self, p):
        """Dachhöhe an beliebigen Punkten: nächstgelegene Dachfläche."""
        d = np.array([shapely.distance(f, shapely.points(p)) for _, f in self.flaechen])
        i = d.argmin(0)
        return np.array([self.hoehe(self.flaechen[k][0], p[n:n+1])[0] for n, k in enumerate(i)])


def strecken(geom):
    return [np.asarray(l.coords) for l in shapely.get_parts(geom) if l.geom_type == "LineString" and l.length > .02]


def netz(haus, kacheln):
    """Liefert (Dachdreiecke [n,3,3], Wandstücke [m,12], mittlere Abweichung zum Scan) oder None.

    kacheln: Funktion (Geometrie, Ursprung) -> Teile je Luftbildkachel"""
    ursprung, boden, basis = haus.u, haus.boden, haus.basis
    poly, dach, flaechen, hoehe = haus.poly, haus.dach, haus.flaechen, haus.hoehe
    dreiecke, waende = [], []
    # Dachflächen
    for i, f in flaechen:
        for t in kacheln(f, ursprung):
            for d in shapely.get_parts(shapely.constrained_delaunay_triangles(t)):
                p = np.asarray(orient(d).exterior.coords)[:3]
                dreiecke.append(np.column_stack([p + ursprung, hoehe(i, p)]))
    # Wandstück: x1 y1 x2 y2 oben1 oben2 unten1 unten2 basis Versatz Länge Art (0 Fassade, 1 Blende, 2 Dachstufe)
    def wand(p, zo, zu_, versatz, laenge, art):
        waende.append([*(p[0] + ursprung), *(p[1] + ursprung), *zo, *zu_, basis, versatz, laenge, art])
    weich = [(i, f.buffer(.001)) for i, f in flaechen]
    for ringg in [poly.exterior, *poly.interiors]:
        c = np.asarray(ringg.coords)
        for a, b in zip(c[:-1], c[1:]):
            lang = np.hypot(*(b - a))
            if lang < .05:
                continue
            kante = LineString([a, b])
            for i, f in weich:
                for s in strecken(shapely.intersection(kante, f)):
                    s = s[[0, -1]]
                    if np.hypot(*(s[1] - s[0])) < .02:
                        continue
                    if (s[1] - s[0]) @ (b - a) < 0:
                        s = s[::-1]
                    w = boden(s[:, 0] + ursprung[0], s[:, 1] + ursprung[1])
                    wand(s, hoehe(i, s) - .02, w, np.hypot(*(s[0] - a)), lang, 0)
    # Dachkante (Blende) und Stufen zwischen Dachflächen
    rand = dach.boundary
    for k, (i, f) in enumerate(flaechen):
        for s in strecken(shapely.line_merge(shapely.intersection(f.boundary, rand.buffer(.002)))):
            for a, b in zip(s[:-1], s[1:]):
                if np.hypot(*(b - a)) > .05:
                    p = np.array([a, b]); zo = hoehe(i, p)
                    wand(p, zo, zo - BLENDE, 0, 0, 1)
        for j, h in flaechen[k + 1:]:
            if i == j:
                continue
            for s in strecken(shapely.line_merge(shapely.intersection(f.boundary, h.boundary))):
                for a, b in zip(s[:-1], s[1:]):
                    p = np.array([a, b]); z1, z2 = hoehe(i, p), hoehe(j, p)
                    if np.abs(z1 - z2).max() > .04:
                        wand(p, np.maximum(z1, z2), np.minimum(z1, z2), 0, 0, 2)
    if not dreiecke:
        return None
    abw = np.abs(np.take_along_axis(haus.xy @ haus.ebenen[:, :2].T + haus.ebenen[:, 2], haus.zu[:, None], 1)[:, 0] - haus.z)
    return np.array(dreiecke), np.array(waende), float(np.median(abw))
