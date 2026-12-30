"""Sucht je Haus die einfachste Dachform, die den Laserscan erklärt.

Kandidaten für First-, Kehl- und Stufenlinien entstehen aus Schnittgeraden benachbarter Dachebenen, aus Höhensprüngen
und aus verlängerten Hauskanten. Danach fallen alle Linien weg, deren Nutzen (kleinerer Fehler) die zusätzliche
Kompliziertheit nicht aufwiegt."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

KAPPE = 1.0     # m; größere Abweichungen zählen nicht mehr stärker (verwaschene Kanten, Kamine)
RAND = .09      # Kosten je Meter Kante zwischen zwei Dachflächen
LINIE = .5      # Kosten je Trennlinie
FLAECHE = 1.1   # Kosten je Dachfläche


def hausachse(umriss):
    d = np.diff(np.asarray(umriss.exterior.coords), axis=0)
    l = np.hypot(*d.T)
    return np.angle(np.sum(l ** 2 * np.exp(4j * np.arctan2(d[:, 1], d[:, 0])))) / 4


def ebene_an(xy, z, w):
    """Robuste Ausgleichsebene; fast flache werden waagrecht."""
    g = w.copy()
    for _ in range(4):
        A = np.column_stack([xy, np.ones(len(xy))]) * g[:, None]
        e = np.linalg.lstsq(A, z * g, rcond=None)[0]
        r = np.abs(xy @ e[:2] + e[2] - z)
        g = w / np.maximum(r, .1)
    s = np.hypot(*e[:2])
    if s < .06 or s > 2.2:
        return np.array([0, 0, np.median(z)])
    return e


def rasten(e, achse, xy, z):
    s = np.hypot(*e[:2])
    if s < .06:
        return e
    r = np.arctan2(e[1], e[0])
    q = achse + np.round((r - achse) / (np.pi / 2)) * np.pi / 2
    if abs(r - q) < np.radians(14):
        e = np.array([s * np.cos(q), s * np.sin(q), 0])
        e[2] = np.median(z - xy @ e[:2])
    return e


def fehler(xy, z, w, ebenen):
    return np.minimum(np.abs(xy @ ebenen[:, :2].T + ebenen[:, 2] - z[:, None]), KAPPE) * w[:, None]


def beschrifte(kosten, seiten, wahl):
    """Je Zelle der Linienanordnung die passendste Ebene."""
    n = len(kosten)
    code = seiten[:, wahl] @ (1 << np.arange(len(wahl), dtype=np.int64)) if len(wahl) else np.zeros(n, np.int64)
    o = np.argsort(code, kind="stable")
    c = code[o]
    start = np.flatnonzero(np.r_[True, c[1:] != c[:-1]])
    beste = np.add.reduceat(kosten[o], start, axis=0).argmin(1)
    aus = np.empty(n, int)
    aus[o] = np.repeat(beste, np.diff(np.r_[start, n]))
    return aus


def energie(kosten, seiten, wahl, paare):
    zu = beschrifte(kosten, seiten, wahl)
    return (kosten[np.arange(len(zu)), zu].sum() + RAND * (zu[paare[:, 0]] != zu[paare[:, 1]]).sum()
            + LINIE * len(wahl) + FLAECHE * len(np.unique(zu))), zu


def ausduennen(kosten, seiten, wahl, paare):
    """Linien entfernen, solange die Beschreibung dadurch nicht schlechter wird."""
    e, _ = energie(kosten, seiten, wahl, paare)
    for _ in range(3):
        vorher = len(wahl)
        for _, i in sorted((energie(kosten, seiten, wahl[wahl != i], paare)[0], i) for i in wahl):
            t = wahl[wahl != i]
            et, _ = energie(kosten, seiten, t, paare)
            if et <= e + 1e-9:
                e, wahl = et, t
        if len(wahl) == vorher:
            break
    return e, wahl


def aufbauen(kosten, seiten, alle, paare):
    """Umgekehrt: bei null beginnen und jeweils die nützlichste Linie ergänzen."""
    wahl = np.zeros(0, int)
    e, _ = energie(kosten, seiten, wahl, paare)
    for _ in range(12):
        rest = np.setdiff1d(alle, wahl)
        if len(rest) == 0:
            break
        en, i = min((energie(kosten, seiten, np.r_[wahl, i], paare)[0], i) for i in rest)
        if en > e - .3:
            break
        e, wahl = en, np.r_[wahl, i]
    return wahl


def linien_aus(xy, ebenen, zu, paare, umriss, achse):
    """Kandidaten (Normale x, y, Abstand, Stufe?)."""
    anders = paare[zu[paare[:, 0]] != zu[paare[:, 1]]]
    gruppen = {}
    for i, j in anders:
        gruppen.setdefault(tuple(sorted((zu[i], zu[j]))), []).append((xy[i] + xy[j]) / 2)
    aus = []
    for (a, b), m in sorted(gruppen.items(), key=lambda t: -len(t[1]))[:26]:
        m = np.array(m)
        if len(m) < 2:
            continue
        d = ebenen[a] - ebenen[b]
        l = np.hypot(*d[:2])
        if l > .1 and np.median(np.abs(m @ d[:2] + d[2])) / l < 1.6:
            aus.append((*(d[:2] / l), d[2] / l, 0))
        if not (l > .1 and np.median(np.abs(m @ d[:2] + d[2])) / l < .7):
            for w in (achse, achse + np.pi / 2):  # Stufen laufen parallel zu den Hauskanten
                nrm = np.array([np.cos(w), np.sin(w)])
                t = np.sort(m @ nrm)
                # Häufungen der Übergangspunkte quer zur Achse
                for q in np.split(t, np.flatnonzero(np.diff(t) > .8) + 1):
                    if len(q) >= 3 and np.ptp(q) < 2.6:
                        aus.append((*nrm, -float(np.median(q)), 1))
    c = np.asarray(umriss.exterior.coords)
    d = np.diff(c, axis=0)
    l = np.hypot(*d.T)
    v = np.roll(d, 1, 0)
    kreuz = v[:, 0] * d[:, 1] - v[:, 1] * d[:, 0]
    for i in np.argsort(-l):
        # nur Kanten an einspringenden Ecken: dort setzen Anbauten an
        if l[i] > 1.2 and (kreuz[i] < -.3 or kreuz[(i + 1) % len(d)] < -.3):
            nrm = np.array([d[i][1], -d[i][0]]) / l[i]
            aus.append((*nrm, -float(c[i] @ nrm), 1))
    einzig = []
    for q in aus:
        if not any(abs(abs(q[0] * p[0] + q[1] * p[1]) - 1) < .004 and
                   abs(q[2] - np.sign(q[0] * p[0] + q[1] * p[1]) * p[2]) < .45 for p in einzig):
            einzig.append(q)
    return np.array(einzig[:46]).reshape(-1, 4)


def walme(xy, z, w, start, achse):
    """Walme und Quergiebel haben meist die Neigung des Hauptdachs: gedrehte Ebenen als weitere Kandidaten."""
    s = np.hypot(start[:, 0], start[:, 1])
    haupt = [i for i in range(len(start)) if .15 < s[i] < 1.4][:2]
    aus = []
    for i in haupt:
        for v in range(4):
            r = achse + v * np.pi / 2
            g = s[i] * np.array([np.cos(r), np.sin(r)])
            c = z - xy @ g
            f = ((c - c.min()) / .3).astype(int)
            dichte = np.convolve(np.bincount(f, w), [1, 1, 1], "same")
            m = np.abs(f - dichte.argmax()) <= 1
            aus.append([*g, np.median(c[m])])
    return np.array(aus).reshape(-1, 3)


def suche(xy, z, w, start, umriss):
    """Liefert (Ebenen, Zuordnung je Punkt, Linien [n,4])."""
    achse = hausachse(umriss)
    paare = cKDTree(xy).query_pairs(1.1, output_type="ndarray")
    if len(paare) == 0:
        paare = np.zeros((0, 2), int)
    nachbar = cKDTree(xy).query(xy, k=min(9, len(xy)))[1]
    ebenen = np.vstack([start, walme(xy, z, w, start, achse)])
    beste = None
    for runde in range(3):
        kosten = fehler(xy, z, w, ebenen)
        weich = kosten[nachbar].mean(1) + .5 * kosten
        zu = weich.argmin(1)
        # schlecht erklärte zusammenhängende Bereiche bekommen eine eigene Ebene
        schlecht = np.flatnonzero((np.abs((xy * ebenen[zu, :2]).sum(1) + ebenen[zu, 2] - z) > .45) & (w > .5))
        if len(schlecht) >= 5 and len(ebenen) < 24:
            pb = cKDTree(xy[schlecht]).query_pairs(1.5, output_type="ndarray")
            n, gr = connected_components(coo_matrix((np.ones(len(pb)), pb.T), (len(schlecht),) * 2), False)
            neu = [ebene_an(xy[schlecht[gr == g]], z[schlecht[gr == g]], w[schlecht[gr == g]]) for g in range(n) if (gr == g).sum() >= 5]
            if neu:
                ebenen = np.vstack([ebenen, neu[:8]])
                kosten = fehler(xy, z, w, ebenen)
                zu = (kosten[nachbar].mean(1) + .5 * kosten).argmin(1)
        linien = linien_aus(xy, ebenen, zu, paare, umriss, achse)
        if len(linien) == 0:
            wahl = np.zeros(0, int)
            seiten = np.zeros((len(xy), 0), bool)
        else:
            seiten = xy @ linien[:, :2].T + linien[:, 2] > 0
            wahl = np.arange(len(linien))
        firste = wahl[linien[:, 3] == 0] if len(linien) else wahl
        e, wahl = min((ausduennen(kosten, seiten, w0, paare) for w0 in
                       (wahl, firste, aufbauen(kosten, seiten, wahl, paare))), key=lambda t: t[0])
        e, zu = energie(kosten, seiten, wahl, paare)
        # Entbehrliche Ebenen streichen (fast gleiche Flächen, Splitter), danach überflüssige Linien
        da = np.unique(zu)
        for i in da[np.argsort(np.bincount(zu)[da])]:
            if len(da) < 2:
                break
            t = da[da != i]
            et, zt = energie(kosten[:, t], seiten, wahl, paare)
            if et <= e:
                e, da = et, t
        kosten, ebenen = kosten[:, da], ebenen[da]
        e, wahl = ausduennen(kosten, seiten, wahl, paare)
        e, zu = energie(kosten, seiten, wahl, paare)
        # Ebenen neu einpassen
        neu, umb = [], np.zeros(len(ebenen), int)
        for i in np.unique(zu):
            p = (zu == i) & (kosten[:, i] < .5 * w)
            q = ebene_an(xy[p], z[p], w[p]) if p.sum() >= 5 else ebenen[i]
            umb[i] = len(neu)
            neu.append(rasten(q, achse, xy[p], z[p]) if p.sum() >= 5 else q)
        zu, neu = umb[zu], np.array(neu)
        # Gegenüberliegende Flächen gleich steil
        zahl = np.bincount(zu)
        s = np.hypot(neu[:, 0], neu[:, 1])
        for i in range(len(neu)):
            for j in range(i):
                if min(s[i], s[j]) > .15 and abs(s[i] - s[j]) < .12 * max(s[i], s[j]) and neu[i, :2] @ neu[j, :2] < -.98 * s[i] * s[j]:
                    m = (s[i] * zahl[i] + s[j] * zahl[j]) / (zahl[i] + zahl[j])
                    for t in (i, j):
                        neu[t, :2] *= m / s[t]
                        p = zu == t
                        neu[t, 2] = np.median(z[p] - xy[p] @ neu[t, :2])
                        s[t] = m
        f = fehler(xy, z, w, neu)
        wert = (f[np.arange(len(zu)), zu].sum() + RAND * (zu[paare[:, 0]] != zu[paare[:, 1]]).sum() + LINIE * len(wahl) + FLAECHE * len(neu))
        if beste is None or wert < beste[0] - 1e-6:
            beste = (wert, neu, zu, linien[wahl] if len(linien) else np.zeros((0, 4)))
        ebenen = neu
    return beste[1:]
