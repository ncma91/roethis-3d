"""Bäume und Sträucher aus dem Kronenhöhenmodell (Oberfläche minus Gelände) ableiten."""
import numpy as np
from scipy import ndimage as nd

LAUB, NADEL = 0, 1


def _maxima(h, erlaubt):
    """Baumspitzen; das Suchfenster wächst mit der Baumhöhe, weil hohe Bäume breitere Kronen haben."""
    aus = np.zeros(h.shape, bool)
    for von, bis, fenster in ((1.2, 4, 3), (4, 11, 5), (11, 60, 7)):
        aus |= (h == nd.maximum_filter(h, size=fenster)) & (h > von) & (h <= bis)
    return np.nonzero(aus & erlaubt)


def _abdeckung(form, r, s, radius):
    """Vereinigung aller Kronenkreise als Raster."""
    aus = np.zeros(form, bool)
    klassen = np.ceil(radius * 2) / 2
    for k in np.unique(klassen):
        punkte = np.ones(form, bool)
        w = klassen == k
        punkte[r[w], s[w]] = False
        aus |= nd.distance_transform_edt(punkte) <= k
    return aus


def baeume(ndom, haus, farbe):
    """ndom: Höhe über Gelände, haus: Gebäudemaske, farbe: Luftbild [h,b,3] in 0..1.

    Liefert Zeile, Spalte, Höhe, Kronenradius, Farbe und Art."""
    h = np.where(nd.binary_dilation(haus), 0, np.clip(ndom, 0, 60)).astype("float32")
    # Niedriges nur übernehmen, wenn es grün und flächig ist (keine Autos, Zäune, Folientunnel)
    gruen = 2 * farbe[..., 1] - farbe[..., 0] - farbe[..., 2]
    dicht = nd.uniform_filter((h > 1.1).astype("float32"), 3) > .6
    krone = (dicht & (h > 1.2) & ((gruen > .035) | (h > 5))) | ((h > 5) & dicht)
    # Heller, farbloser Belag (Beton, Kies, Blech) ist keine Krone, auch wenn er erhöht liegt
    bunt = farbe.max(2) - farbe.min(2)
    krone &= ~(nd.uniform_filter(((farbe.mean(2) > .45) & (bunt < .09)).astype("float32"), 3) > .6)
    krone &= nd.uniform_filter(krone.astype("float32"), 3) > .4
    glatt = nd.gaussian_filter(h, .9)

    r, s = _maxima(glatt, krone)
    marken = np.where(krone, 0, -1).astype("int32")
    marken[r, s] = np.arange(1, len(r) + 1)
    gebiet = nd.watershed_ift((6000 - np.clip(glatt, 0, 60) * 100).astype("uint16"), marken, np.ones((3, 3), int))
    flaeche = np.bincount(gebiet[gebiet > 0], minlength=len(r) + 1)[1:]
    hoehe = np.maximum(h[r, s], glatt[r, s])
    radius = np.sqrt(np.maximum(flaeche, 1) / np.pi) * 1.2
    radius = np.clip(radius, .7 + .05 * hoehe, np.minimum(.5 * hoehe + .4, 6.5))
    teile = [(r, s, hoehe, radius)]

    # Lücken im Kronendach auffüllen, bis die gescannte Fläche weitgehend bedeckt ist
    bedeckt = _abdeckung(h.shape, r, s, radius)
    for _ in range(2):
        offen = krone & ~bedeckt
        tiefe = nd.distance_transform_edt(offen)
        spitze = (tiefe == nd.maximum_filter(tiefe, size=5)) & (tiefe >= 1.4)
        # Bei gleich tiefen Nachbarn nur einen behalten
        nr, n = nd.label(spitze, np.ones((3, 3)))
        if n == 0:
            break
        m = np.array(nd.center_of_mass(spitze, nr, np.arange(1, n + 1))).round().astype(int)
        r2, s2 = m[:, 0], m[:, 1]
        h2 = nd.maximum_filter(glatt, 3)[r2, s2]
        ok = h2 > 1.2
        r2, s2, h2 = r2[ok], s2[ok], h2[ok]
        rad2 = np.clip(tiefe[r2, s2] * 1.4 + .5, .8 + .04 * h2, np.minimum(.5 * h2 + .4, 5))
        teile.append((r2, s2, h2, rad2))
        bedeckt |= _abdeckung(h.shape, r2, s2, rad2)
    r, s, hoehe, radius = (np.concatenate(t) for t in zip(*teile))
    print(f"Kronendach: {(krone & bedeckt).sum() / max(krone.sum(), 1):.0%} von {krone.sum() / 1e4:.0f} ha mit Bäumen bedeckt")

    # Art schätzen: Nadelbäume fallen ab der Spitze steil ab und sind im Luftbild dunkler und weniger grün
    ring = np.mean([h[np.clip(r + a, 0, h.shape[0] - 1), np.clip(s + b, 0, h.shape[1] - 1)]
                    for a, b in ((2, 0), (-2, 0), (0, 2), (0, -2), (1, 1), (-1, -1), (1, -1), (-1, 1))], 0)
    weich = np.dstack([nd.uniform_filter(farbe[..., i], 5) for i in range(3)])[r, s]
    hell = weich.mean(1)
    gruenanteil = (2 * weich[:, 1] - weich[:, 0] - weich[:, 2]) / np.maximum(hell, .05)
    punkte = np.clip((hoehe - ring) / 4, 0, 1.2) + (.32 - hell) * 2.0 + (.22 - gruenanteil) * 1.5
    nadel = (punkte > .42) & (hoehe > 7) & (radius < .32 * hoehe)
    return r, s, hoehe, radius, weich, np.where(nadel, NADEL, LAUB)
