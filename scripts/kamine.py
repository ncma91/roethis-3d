"""Kamine und kleine Dachaufbauten im 10-cm-Luftbild: heller Klotz mit schmalem Schlagschatten auf geneigtem Dach."""
import cv2
import numpy as np
import shapely

from haeuser import verteile


def filter_(bild, g, winkel):
    """(Schattenwert, Helligkeit des Klotzes) je Bildpunkt; winkel: Schattenrichtung in Bildkoordinaten."""
    l = cv2.cvtColor(bild, cv2.COLOR_BGR2LAB)[..., 0].astype("float32")
    n = int(1.9 / g)
    y, x = np.mgrid[-n:n + 1, -n:n + 1] * g
    c, s = np.cos(winkel), np.sin(winkel)
    laengs, quer = x * c + y * s, -x * s + y * c
    def mittel(m):
        k = m.astype("float32")
        return cv2.filter2D(l, -1, k / k.sum(), borderType=cv2.BORDER_REPLICATE)
    vorn = (laengs > .42) & (laengs < 1.15)
    schatten = mittel(vorn & (np.abs(quer) < .2))
    seite = [mittel(vorn & (q * quer > .5) & (q * quer < .95)) for q in (-1, 1)]
    hinten = mittel((laengs < -.5) & (laengs > -1.1) & (np.abs(quer) < .3))
    klotz = mittel((np.abs(laengs) < .24) & (np.abs(quer) < .24))
    weit = [mittel((np.abs(x - 1.45 * np.cos(a)) < .22) & (np.abs(y - 1.45 * np.sin(a)) < .22)) for a in winkel + np.radians([60, 120, 180, 240, 300])]
    umfeld = np.array([*seite, hinten, *weit])
    unruhe = np.sort(umfeld, 0)[-2] - np.sort(umfeld, 0)[1]  # Dachfläche rundum gleichmäßig?
    return np.minimum(np.minimum(*seite), hinten) - schatten, klotz - schatten, klotz - np.median(umfeld, 0), unruhe


def finde(haeuser, formen, kippen, luft, schwelle=25):
    """Liste [Ost, Nord, Höhe Dach, Höhe First, Drehung, r, g, b, Hausnummer]."""
    proben = []
    for nr, h in haeuser.items():
        w, u, o, n = formen[nr].bounds
        if h.steil and formen[nr].area > 60 and luft.hat_fein(w - 3, u - 3, o + 3, n + 3):
            proben.append(nr)
    if not proben:
        return []

    def punkte(nr, winkel):
        h, k = haeuser[nr], kippen[nr]
        w, u, o, n = formen[nr].bounds
        bild, bw, bn, g = luft.ausschnitt(w - 4, u - 4, o + 4, n + 4, True)
        aus, rand = [], (h.dach if h.dach is not None else h.poly).buffer(-1.3)
        s, kontrast, hell, unruhe = filter_(bild, g, winkel)
        for i, f in h.flaechen:
            if np.hypot(*h.ebenen[i][:2]) < .2 or f.area < 12:
                continue
            innen = f.buffer(-.35).intersection(rand)
            if innen.is_empty:
                continue
            a, b, c, d = innen.bounds
            gx, gy = (q.ravel() for q in np.meshgrid(np.arange(a, c, g), np.arange(b, d, g)))
            q = shapely.contains_xy(innen, gx, gy)
            p = np.column_stack([gx[q], gy[q]])
            if len(p) == 0:
                continue
            z = h.hoehe(i, p)
            e = p + h.u
            e = e + k * (z - h.basis + .6)[:, None]
            sx = np.clip(((e[:, 0] - bw) / g).astype(int), 0, s.shape[1] - 1)
            sy = np.clip(((bn - e[:, 1]) / g).astype(int), 0, s.shape[0] - 1)
            wert = np.where((kontrast[sy, sx] > 26) & (hell[sy, sx] > 9) & (unruhe[sy, sx] < 24), s[sy, sx], 0)
            j = wert.argmax()
            aus.append((wert[j], i, p[j], z[j], bild[sy[j], sx[j]][::-1]))
        return aus

    # Schattenrichtung: über viele Häuser am deutlichsten
    stich = proben[::max(1, len(proben) // 60)]
    winkel = np.radians(np.arange(0, 360, 15))
    guete = [np.mean([max((t[0] for t in punkte(nr, a)), default=0) for nr in stich]) for a in winkel]
    a = winkel[int(np.argmax(guete))]
    fein = a + np.radians([-10, -5, 0, 5, 10])
    a = fein[int(np.argmax([np.mean([max((t[0] for t in punkte(nr, b)), default=0) for nr in stich]) for b in fein]))]
    print(f"Kamine: Schattenrichtung {np.degrees(a):.0f}° (Bild), Güte {max(guete):.1f} gegen {np.median(guete):.1f}")
    aus = []
    alle = verteile(lambda nr: punkte(nr, a), proben)
    for nr in proben:
        h = haeuser[nr]
        beste = sorted((t for t in alle[nr] if t[0] > schwelle), key=lambda t: -t[0])[:3]
        first = max(float(h.hoehe(i, np.asarray(f.exterior.coords)).max()) for i, f in h.flaechen)
        for wert, i, p, z, rgb in beste:
            r = np.arctan2(h.ebenen[i][1], h.ebenen[i][0])
            aus.append([*(p + h.u), float(z), first, float(r), *(int(v) for v in rgb), nr, float(wert)])
    return aus
