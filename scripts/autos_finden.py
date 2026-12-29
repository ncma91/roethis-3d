"""Findet Autos auf dem Luftbild (YOLO11-OBB, Klasse "small/large vehicle") -> data/autos/autos.json

Nur bei neuem Luftbild nötig. Braucht zusätzlich: pip install ultralytics opencv-python-headless
Aufruf:  python scripts/autos_finden.py suche MODELL.pt NR ANZAHL   (Teil NR von ANZAHL -> autos_teil_NR.json)
         python scripts/autos_finden.py sammle                      (alle Teile zusammenführen)
"""
import functools, json, sys
from pathlib import Path

import cv2
import numpy as np

# Kleine Ausschnitte stark vergrößert: Das Modell kennt Autos nur in dieser Bildgröße.
FENSTER, SCHRITT, FAKTOR = 204, 176, 5
stand = json.loads(Path("data/stand.json").read_text("utf-8"))
w, s, o, n = stand["bbox"]
kacheln = {p.stem: p for p in sorted(Path("data/luftbild").glob("*.jpg"))}
nr = lambda k: tuple(map(int, k.split("_")))
zeilen, spalten = (max(nr(k)[i] for k in kacheln) + 1 for i in (0, 1))
px = cv2.imread(str(kacheln["00_00"])).shape[0]
g = 512 / px
bild = np.zeros((zeilen * px, spalten * px, 3), "uint8")
for k, p in kacheln.items():
    r, c = nr(k)
    bild[r*px:(r+1)*px, c*px:(c+1)*px] = cv2.imread(str(p))
# Fenster ohne befestigte Flächen/Gebäude überspringen (Wald, Wiese)
import geopandas as gpd
from rasterio.features import rasterize
from rasterio.transform import from_origin
nfl = gpd.read_file("data/kataster/kataster.gpkg", layer="nutzung")
fest = nfl[nfl["NS"].astype(int).isin([41, 42, 83, 84, 95, 96])]
maske = rasterize(fest.geometry, out_shape=(int(n - s), int(o - w)), transform=from_origin(w, n, 1, 1))
# Feines Luftbild (10 cm), wo vorhanden: größere Ausschnitte, bessere Treffer
F = json.loads(Path("data/luftbild_fein/stand.json").read_text()) if Path("data/luftbild_fein/stand.json").exists() else None
fein = {tuple(k) for k in F["kacheln"]} if F else set()
FW, FS, gf = 683, 580, (F["kachel"] / F["px"] if F else 0)
im_feinen = lambda ost, sued: F is not None and (int(sued // F["kachel"]), int(ost // F["kachel"])) in fein


def feiner_ausschnitt(y, x):
    """Ausschnitt FW x FW aus dem feinen Mosaik, y/x in dessen Pixeln."""
    aus, p = np.zeros((FW, FW, 3), "uint8"), F["px"]
    for r in range(y // p, (y + FW - 1) // p + 1):
        for c in range(x // p, (x + FW - 1) // p + 1):
            if (r, c) in fein:
                k = kachel_fein(r, c)
                y0, x0, y1, x1 = max(y, r*p), max(x, c*p), min(y + FW, (r+1)*p), min(x + FW, (c+1)*p)
                aus[y0-y:y1-y, x0-x:x1-x] = k[y0-r*p:y1-r*p, x0-c*p:x1-c*p]
    return aus


@functools.lru_cache(24)
def kachel_fein(r, c):
    return cv2.imread(f"data/luftbild_fein/{r:02d}_{c:02d}.jpg")


fenster = []
for y in range(0, bild.shape[0] - FENSTER + SCHRITT, SCHRITT):
    for x in range(0, bild.shape[1] - FENSTER + SCHRITT, SCHRITT):
        y0, x0 = min(y, bild.shape[0] - FENSTER), min(x, bild.shape[1] - FENSTER)
        m = maske[int(y0*g):int((y0+FENSTER)*g), int(x0*g):int((x0+FENSTER)*g)]
        if m.mean() > .06 and not all(im_feinen((x0 + i) * g, (y0 + j) * g) for i in (0, FENSTER - 1) for j in (0, FENSTER - 1)):
            fenster.append((y0, x0, False))
if F:
    p = F["px"]
    for y in range(0, zeilen * int(512 / F["kachel"]) * p - FW, FS):
        for x in range(0, spalten * int(512 / F["kachel"]) * p - FW, FS):
            if any((r, c) in fein for r in (y // p, (y + FW) // p) for c in (x // p, (x + FW) // p)):
                fenster.append((y, x, True))
if sys.argv[1] == "suche":
    from ultralytics import YOLO
    modell = YOLO(sys.argv[2])
    teil, anzahl = int(sys.argv[3]), int(sys.argv[4])
    fenster = fenster[teil::anzahl]
    print(len(fenster), "Fenster", flush=True)
    clahe = cv2.createCLAHE(1.5, (6, 6))
    funde = []
    for i, (y, x, f10) in enumerate(fenster):
        W, fakt, m_px = (FW, 1024 / FW, gf) if f10 else (FENSTER, FAKTOR, g)
        lab = cv2.cvtColor(feiner_ausschnitt(y, x) if f10 else bild[y:y+FENSTER, x:x+FENSTER], cv2.COLOR_BGR2LAB)
        lab[..., 0] = clahe.apply(lab[..., 0])
        # Beim groben Bild treffen getauschte Farbkanäle besser, beim feinen die richtigen
        a = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR if f10 else cv2.COLOR_LAB2RGB)
        for gedreht in (False, True):
            b = cv2.resize(np.rot90(a).copy() if gedreht else a, (1024, 1024) if f10 else None, fx=0 if f10 else fakt, fy=0 if f10 else fakt, interpolation=cv2.INTER_CUBIC)
            e = modell.predict(b, imgsz=1024, conf=.25 if f10 else .12, classes=[9, 10], verbose=False)[0]
            for (cx, cy, bw, bh, rot), c, k in zip(e.obb.xywhr.tolist(), e.obb.conf.tolist(), e.obb.cls.tolist()):
                cx, cy = cx / fakt, cy / fakt
                if gedreht:
                    cx, cy, rot = W - cy, cx, rot + np.pi / 2
                if bw < bh:
                    bw, bh, rot = bh, bw, rot + np.pi / 2
                cx, cy = x + cx, y + cy
                ost, sued = cx * m_px, cy * m_px
                if not f10 and im_feinen(ost, sued):
                    continue  # hier zählt nur das feine Bild
                funde.append((c, w + ost, n - sued, bw/fakt*m_px, bh/fakt*m_px, -rot, int(k) == 9, ost / g, sued / g))
        if i % 200 == 0:
            print(i, len(funde), flush=True)
    Path(f"autos_teil_{teil}.json").write_text(json.dumps(funde))
    sys.exit()

funde = [tuple(f) for p in Path(".").glob("autos_teil_*.json") for f in json.loads(p.read_text())]
# Doppelte aus überlappenden Fenstern entfernen, Farbe aus der Fahrzeugmitte
funde.sort(reverse=True)
gut = []
for f in funde:
    if any(abs(f[1]-q[1]) < 3 and abs(f[2]-q[2]) < 3 and np.hypot(f[1]-q[1], f[2]-q[2]) < max(1.3, min(f[4], q[4]) * .75) for q in gut):
        continue
    if 2.6 < f[3] < 19 and 1.2 < f[4] < 4:
        gut.append(f)
autos = []
for c, e, no, l, b, rot, gross, cx, cy in gut:
    x, y = int(cx), int(cy)
    if maske[min(maske.shape[0]-1, int(y*g)), min(maske.shape[1]-1, int(x*g))] == 0:  # Garten/Wiese: nur sichere, nicht grüne Funde
        m = bild[max(0, y-6):y+7, max(0, x-6):x+7].reshape(-1, 3).mean(0)
        if c < .3 or 2*m[1] - m[0] - m[2] > 18:
            continue
    farbe = np.median(bild[max(0, y-3):y+4, max(0, x-3):x+4].reshape(-1, 3), 0)[::-1]
    autos.append([round(e, 2), round(no, 2), round(l, 2), round(b, 2), round(rot % np.pi, 3), int(gross), *map(int, farbe), round(c, 2)])
ziel = Path("data/autos/autos.json")
ziel.parent.mkdir(parents=True, exist_ok=True)
ziel.write_text(json.dumps({"felder": "Ost, Nord, Länge, Breite, Winkel, Lkw, R, G, B, Sicherheit", "autos": autos}), "utf-8")
print(len(autos), "Fahrzeuge")
