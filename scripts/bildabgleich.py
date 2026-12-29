"""Bringt Hausmodelle und Luftbild zur Deckung.

Ein normales Orthofoto ist nur am Boden lagetreu: Alles Hohe ist um k * Höhe versetzt. Hier wird
 1. dieser Kippvektor k je Haus aus Dachkanten bestimmt und mit den Nachbarn abgeglichen,
 2. die Traufkante jeder Hausseite im Bild gesucht (echter Dachvorsprung),
 3. das Bild entzerrt: Dachpixel an ihre wahre Lage, der freigewordene Streifen vom Umfeld gefüllt.
"""
import functools
import json

import cv2
import numpy as np
import shapely
import shapely.affinity
from shapely.geometry import LineString, Polygon
from shapely.geometry.polygon import orient


class Luftbild:
    """Zugriff auf feines (10 cm) und grobes (25 cm) Luftbild in Landeskoordinaten."""

    def __init__(self, daten, bbox, kachel):
        self.daten, self.bbox = daten, bbox
        px = cv2.imread(str(daten / "luftbild/00_00.jpg")).shape[0]
        self.grob = (kachel, px)
        self.zeilen, self.spalten = int((bbox[3] - bbox[1]) // kachel), int((bbox[2] - bbox[0]) // kachel)
        f = daten / "luftbild_fein/stand.json"
        f = json.loads(f.read_text()) if f.exists() else None
        self.fein = (f["kachel"], f["px"]) if f else None
        self.da = {tuple(k) for k in f["kacheln"]} if f else set()

    @functools.lru_cache(48)
    def _lies(self, fein, r, s):
        return cv2.imread(str(self.daten / ("luftbild_fein" if fein else "luftbild") / f"{r:02d}_{s:02d}.jpg"))

    def hat_fein(self, w, u, o, n):
        k = self.fein[0] if self.fein else 1
        return bool(self.fein) and all((int((self.bbox[3] - y) // k), int((x - self.bbox[0]) // k)) in self.da for x in (w, o) for y in (u, n))

    def ausschnitt(self, w, u, o, n, fein):
        """(Bild, West, Nord, m je Pixel), auf Pixelraster eingerastet."""
        k, px = self.fein if fein else self.grob
        g = k / px
        x0, y0 = int(np.floor((w - self.bbox[0]) / g)), int(np.floor((self.bbox[3] - n) / g))
        b, h = int(np.ceil((o - w) / g)) + 1, int(np.ceil((n - u) / g)) + 1
        aus = np.zeros((h, b, 3), "uint8")
        if fein and any((r, s) not in self.da for r in range(y0 // px, (y0 + h - 1) // px + 1) for s in range(x0 // px, (x0 + b - 1) // px + 1)):
            # Lücken im feinen Bild mit dem groben füllen
            q, qw, qn, qg = self.ausschnitt(w - 1, u - 1, o + 1, n + 1, False)
            x, y = np.meshgrid(np.arange(b, dtype="float32"), np.arange(h, dtype="float32"))
            aus = cv2.remap(q, (self.bbox[0] + (x0 + x + .5) * g - qw) / np.float32(qg) - .5,
                            (qn - self.bbox[3] + (y0 + y + .5) * g) / np.float32(qg) - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        for r in range(y0 // px, (y0 + h - 1) // px + 1):
            for s in range(x0 // px, (x0 + b - 1) // px + 1):
                if (fein and (r, s) not in self.da) or r < 0 or s < 0:
                    continue
                t = self._lies(fein, r, s) if r < self.zeilen and s < self.spalten or fein else None
                if t is None:
                    continue
                a0, b0, a1, b1 = max(y0, r*px), max(x0, s*px), min(y0+h, (r+1)*px), min(x0+b, (s+1)*px)
                aus[a0-y0:a1-y0, b0-x0:b1-x0] = t[a0-r*px:a1-r*px, b0-s*px:b1-s*px]
        return aus, self.bbox[0] + x0 * g, self.bbox[3] - y0 * g, g


class Kanten:
    """Kantenstärke quer zu einer Linie an beliebigen Punkten eines Bildausschnitts."""

    def __init__(self, luft, w, u, o, n):
        fein = luft.hat_fein(w, u, o, n)
        bild, self.w, self.n, self.g = luft.ausschnitt(w, u, o, n, fein)
        b = cv2.GaussianBlur(cv2.cvtColor(bild, cv2.COLOR_BGR2LAB), (0, 0), .16 / self.g).astype("float32")
        self.gx, self.gy = (cv2.Sobel(b, cv2.CV_32F, *d, ksize=3) for d in ((1, 0), (0, 1)))
        staerke = np.sqrt((self.gx ** 2 + self.gy ** 2).sum(2))
        self.norm = max(float(np.percentile(staerke, 93)), 1e-3)
        self.fein = fein

    def __call__(self, p, nrm):
        s = np.clip(((p[..., 0] - self.w) / self.g).astype(int), 0, self.gx.shape[1] - 1)
        z = np.clip(((self.n - p[..., 1]) / self.g).astype(int), 0, self.gx.shape[0] - 1)
        q = self.gx[z, s] * nrm[..., 0:1] - self.gy[z, s] * nrm[..., 1:2]
        return np.minimum(np.sqrt((q ** 2).sum(-1)) / self.norm, 1.2)


def punkte(a, b, za, zb, schritt=.3):
    n = max(2, int(np.hypot(*(b - a)) / schritt))
    t = (np.arange(n) + .5)[:, None] / n
    d = (b - a) / max(np.hypot(*(b - a)), 1e-9)
    return a + (b - a) * t, np.repeat([[d[1], -d[0]]], n, 0), (za + (zb - za) * t[:, 0])


def kippung(haus, kanten):
    """Kippvektor k (m Versatz je m Höhe) eines Hauses, dazu Güte; None wenn zu wenig Struktur."""
    P, N, H, D = [], [], [], []
    c = np.asarray(haus.umriss.exterior.coords)
    for a, b in zip(c[:-1], c[1:]):
        if np.hypot(*(b - a)) > 1.5:
            q, n, _ = punkte(a, b, 0, 0)
            P.append(q); N.append(n); H.append(haus.traufhoehe(q)); D.append(np.ones(len(q)))
    for a, b, z1, z2 in haus.innenkanten():
        if np.hypot(*(b - a)) > 1.5:
            q, n, h = punkte(a, b, *np.maximum(z1, z2))
            P.append(q); N.append(n); H.append(h); D.append(np.zeros(len(q)))
    P, N, H, D = (np.concatenate(v) for v in (P, N, H, D))
    P = P + haus.u
    h = H - haus.boden(P[:, 0], P[:, 1])
    if len(P) < 30 or np.median(h) < 2.5:
        return None
    k = np.arange(-.22, .2201, .02)
    kx, ky = np.meshgrid(k, k)
    best = None
    for d in (.2, .5, .8, 1.1):
        q = P + N * (D * d)[:, None]
        w = kanten(q + np.stack([kx, ky], -1)[:, :, None] * h[:, None], np.broadcast_to(N, (*kx.shape, *N.shape))).mean(-1)
        i = np.unravel_index(w.argmax(), w.shape)
        if best is None or w[i] > best[0]:
            best = (w[i], kx[i], ky[i], np.median(w))
    return np.array([best[1], best[2]]), best[0] - best[3]


def guete(haus, kanten, k):
    """Wie gut liegen Firste und Traufen bei Kippvektor k auf Bildkanten?"""
    w = []
    c = np.asarray(haus.umriss.exterior.coords)
    for a, b in zip(c[:-1], c[1:]):
        if np.hypot(*(b - a)) > 1.5:
            q, n, _ = punkte(a, b, 0, 0)
            h = haus.traufhoehe(np.array([a, b])).mean()
            q = q + haus.u
            q = q + k * (h - haus.boden(q[:, 0], q[:, 1]))[:, None]
            w.append((max(kanten(q + n * d, n).mean() for d in (.2, .5, .8)), len(q)))
    for a, b, z1, z2 in haus.innenkanten():
        if np.hypot(*(b - a)) > 1.5:
            q, n, h = punkte(a, b, *np.maximum(z1, z2))
            q = q + haus.u
            w.append((kanten(q + k * (h - haus.boden(q[:, 0], q[:, 1]))[:, None], n).mean(), len(q)))
    return sum(a * b for a, b in w) / max(sum(b for _, b in w), 1)


def glaette(orte, k, guete, radius=170):
    """Kippvektor je Haus aus der Nachbarschaft (gewichteter Median), da er sich im Bild nur langsam ändert."""
    baum = shapely.STRtree(shapely.points(orte))
    gueltig = guete > 0
    aus = np.zeros_like(k)
    for i, p in enumerate(orte):
        for r in (radius, 2 * radius, 5 * radius, 1e5):
            n = np.array([j for j in baum.query(shapely.Point(p).buffer(r)) if gueltig[j]], int)
            if len(n) >= 8:
                break
        if len(n) == 0:
            continue
        g = guete[n] / (40 + np.hypot(*(orte[n] - p).T))
        for a in (0, 1):
            o = np.argsort(k[n, a])
            aus[i, a] = k[n, a][o][np.searchsorted(np.cumsum(g[o]), g.sum() / 2)]
    return aus


def kante_in_bild(haus, kanten, k, a, b, za, zb, versatz, strafe):
    """Bewertet Verschiebungen einer Kante quer zu ihrer Richtung; liefert (bester Versatz, Deutlichkeit)."""
    q, n, h = punkte(a, b, za, zb, .2)
    q = q + haus.u
    q = q + k * (h - haus.boden(q[:, 0], q[:, 1]))[:, None]
    w = kanten(q[None] + n[None] * versatz[:, None, None], np.broadcast_to(n, (len(versatz), *n.shape))).mean(1)
    w = np.convolve(np.pad(w, 1, mode="edge"), [.25, .5, .25], "valid")
    i = (w - strafe).argmax()
    return versatz[i], w[i] - np.median(w)


def traufe(haus, kanten, k, ueber_grund):
    """Dachumriss mit eigenem Vorsprung je Hausseite aus dem Bild.

    ueber_grund(x, y): Höhe über Gelände laut Scan; begrenzt weite Vorsprünge (Schatten, Terrassen)."""
    c = np.asarray(haus.umriss.exterior.coords)[:-1]
    n = len(c)
    erwartet = .6 if haus.steil else .15
    versatz = np.arange(-.3, 4.51, .05)
    d, sicher = np.full(n, np.nan), np.zeros(n)
    nrm = np.zeros((n, 2))
    for i in range(n):
        a, b = c[i], c[(i + 1) % n]
        l = np.hypot(*(b - a))
        nrm[i] = np.array([(b - a)[1], -(b - a)[0]]) / l
        if l < 1.8:
            continue
        z = haus.traufhoehe(np.array([a, b]))
        m = (a + b) / 2 + haus.u
        scan = ueber_grund(*(m[:, None] + nrm[i][:, None] * versatz))
        h = z.mean() - haus.boden(*m[:, None])[0]
        strafe = .16 * np.minimum(np.abs(versatz - erwartet), 1.6) + .5 * ((versatz > .9) & (scan < .6 * h))
        d[i], sicher[i] = kante_in_bild(haus, kanten, k, a, b, *z, versatz, strafe)
        if sicher[i] < .1:
            d[i] = np.nan
    ersatz = np.nanmedian(d) if np.isfinite(d).any() else erwartet
    d = np.where(np.isnan(d), ersatz, d)
    ecken = []
    for i in range(n):
        j = i - 1  # Kante vor der Ecke
        det = nrm[j, 0] * nrm[i, 1] - nrm[j, 1] * nrm[i, 0]
        if abs(det) < .26:
            ecken.append(c[i] + (nrm[j] * d[j] + nrm[i] * d[i]) / 2)
        else:
            q = np.array([d[j], d[i]])
            ecken.append(c[i] + np.array([q[0] * nrm[i, 1] - q[1] * nrm[j, 1], nrm[j, 0] * q[1] - nrm[i, 0] * q[0]]) / det)
    p = Polygon(ecken)
    if not p.is_valid or not .85 < p.area / haus.umriss.area < 2.2 or np.max(np.hypot(*(np.array(ecken) - c).T)) > 6.5:
        p = haus.umriss.buffer(float(np.clip(ersatz, 0, 1)), join_style="mitre", mitre_limit=2)
    return orient(max(shapely.get_parts(p), key=lambda q: q.area))


def stufe(haus, kanten, k):
    """Verschiebt Höhensprünge zwischen Dachteilen auf die im Bild sichtbare Kante."""
    versatz = np.arange(-1.3, 1.31, .05)

    def f(linie, i, j):
        s = linie.intersection(haus.umriss)
        s = max((g for g in shapely.get_parts(s) if g.geom_type == "LineString"), key=lambda g: g.length, default=None)
        if s is None or s.length < 2:
            return linie
        p = np.asarray(s.coords)[[0, -1]]
        z = np.maximum(haus.hoehe(i, p), haus.hoehe(j, p))
        d, sicher = kante_in_bild(haus, kanten, k, p[0], p[1], *z, versatz, .1 * np.abs(versatz))
        if sicher < .12:
            return linie
        r = (p[1] - p[0]) / np.hypot(*(p[1] - p[0]))
        return shapely.affinity.translate(linie, r[1] * d, -r[0] * d)
    return f


class Entzerrer:
    """Erzeugt aus dem Luftbild ein lagetreues Bild (True Orthophoto) für alle modellierten Häuser."""

    def __init__(self, haeuser, k, tuerme, boden):
        self.h, self.k, self.boden = haeuser, k, boden
        self.nr = list(haeuser)
        self.baum = shapely.STRtree([shapely.affinity.translate(haeuser[i].dach, *haeuser[i].u) for i in self.nr])
        self.tuerme = tuerme

    @staticmethod
    def _maske(form, polys, w, n, g):
        m = np.zeros(form, "uint8")
        for p in polys:
            cv2.fillPoly(m, [np.round((np.asarray(p) - [w, n]) * [1 / g, -1 / g] * 16 - 8).astype(int)], 1, shift=4)
        return m

    def __call__(self, bild, w, n, g):
        """bild: Ausschnitt mit Rand, damit Nachbarkacheln nahtlos zusammenpassen."""
        form = bild.shape[:2]
        rahmen = shapely.box(w, n - form[0] * g, w + form[1] * g, n)
        for t in self.tuerme:  # Turm steht im Bild schräg über dem Schiff: entfernen
            if rahmen.intersects(shapely.Point(t["ost"], t["nord"]).buffer(12)):
                m = self._maske(form, t["bildspur"], w, n, g)
                bild = cv2.inpaint(bild, cv2.dilate(m, np.ones((3, 3), "uint8")), 5, cv2.INPAINT_TELEA)
        treffer = [self.nr[i] for i in self.baum.query(rahmen)]
        if not treffer:
            return bild
        aus, spur, dachmaske = bild.copy(), np.zeros(form, "uint8"), np.zeros(form, "uint8")
        sx = np.zeros(form, "float32"); sy = np.zeros(form, "float32")
        for i in sorted(treffer, key=lambda q: self.h[q].oben):
            h, k = self.h[i], self.k[i]
            for e, f in h.flaechen:
                c = np.asarray(f.exterior.coords)
                hc = h.hoehe(e, c) - h.boden(*(c + h.u).T)
                spur |= self._maske(form, [c + h.u + k * (hc * t)[:, None] for t in (0, .25, .5, .75, 1)], w, n, g)
                m = self._maske(form, [c + h.u], w, n, g).astype(bool)
                if not m.any():
                    continue
                dachmaske[m] = 1
                z, s = np.nonzero(m)
                p = np.column_stack([w + (s + .5) * g, n - (z + .5) * g])
                q = p + k * np.maximum(h.hoehe(e, p - h.u) - h.boden(*p.T), 0)[:, None]
                sx[z, s], sy[z, s] = (q[:, 0] - w) / g - .5, (n - q[:, 1]) / g - .5
        dach = cv2.remap(bild, sx, sy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        streifen = cv2.dilate(spur, np.ones((3, 3), "uint8")) & (1 - dachmaske)
        # Dach vor dem Auffüllen durch Umgebung ersetzen, sonst läuft Dachfarbe in den Streifen
        kn = max(3, int(round(.5 / g)) | 1)
        auffuellen = (streifen | cv2.erode(dachmaske, np.ones((3, 3), "uint8"))).astype("uint8")
        rand = cv2.dilate(streifen, np.ones((kn, kn), "uint8")) & auffuellen
        boden = bild.copy()
        if rand.any():
            klein = cv2.inpaint(boden, rand, 4, cv2.INPAINT_TELEA)
            aus[streifen > 0] = klein[streifen > 0]
        aus[dachmaske > 0] = dach[dachmaske > 0]
        return aus


def turmspur(t, k):
    """Bildbereich, den ein Turm im gekippten Luftbild verdeckt (Umrisse in steigender Höhe)."""
    a = np.radians(t["winkel"])
    r = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    q = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * (t["breite"] / 2 + .6) @ r.T
    spur = []
    for h in np.arange(0, t["spitze"], .8):
        f = 1 if h < t["giebel"] else max(.05, .55 * (t["spitze"] - h) / (t["spitze"] - t["giebel"]))
        spur.append(np.array([t["ost"], t["nord"]]) + q * f + k * h)
    return spur
