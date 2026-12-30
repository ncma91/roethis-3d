"""Prüft Abruf und Aufbau ohne Internet: Ein lokaler Server spielt BEV und VOGIS mit ERFUNDENEM Gelände.

Aufruf:  python tests/test_ablauf.py [zielordner]     (Ergebnis nur zum Testen, zeigt nicht Röthis)
"""
import gzip, io, json, subprocess, sys, tempfile, threading, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.transform import from_origin
from rasterio.windows import Window
from scipy.spatial import cKDTree
from shapely import affinity
from shapely.geometry import box

WURZEL = Path(__file__).resolve().parent.parent
X0, Y0 = -52200, 239000
zufall = np.random.default_rng(1)

haeuser = []
for i in range(9):
    for j in range(9):
        b, t = zufall.uniform(9, 14), zufall.uniform(8, 11)
        x, y = X0 + 60 + i * 60, Y0 + 60 + j * 60
        haeuser.append((x, y, b, t, zufall.uniform(-20, 20)))
nadeln = zufall.uniform([X0 + 700, Y0], [X0 + 1000, Y0 + 600], (900, 2))


def boden(x, y):
    d = np.maximum(0, x - X0 - 550)
    return 480 + .02 * (x - X0) + d ** 1.5 * .02 + 3 * np.sin(y / 90)


def oberflaeche(x, y):
    z = boden(x, y)
    for hx, hy, b, t, w in haeuser:
        c, s = np.cos(np.radians(w)), np.sin(np.radians(w))
        u, v = (x - hx) * c + (y - hy) * s, -(x - hx) * s + (y - hy) * c
        z = np.where((abs(u) < b / 2) & (abs(v) < t / 2), boden(hx, hy) + 9 - abs(v) * .7, z)
    wald = (x > X0 + 690) & (x < X0 + 1010) & (y > Y0 - 10) & (y < Y0 + 610)
    r, _ = cKDTree(nadeln).query(np.column_stack([x[wald], y[wald]]), distance_upper_bound=3.5)
    z[wald] = np.where(r < 3.5, boden(x[wald], y[wald]) + 22 - np.minimum(r, 9) * 5, z[wald])
    return z


def erzeuge(ordner):
    nach_gk = Transformer.from_crs(3035, 31254, always_xy=True)
    ox, oy = Transformer.from_crs(31254, 3035, always_xy=True).transform(X0 + 400, Y0 + 400)
    sp, ze = int(ox - 4250000) - 1900, int(2700000 - oy) - 1900
    f = Window(sp, ze, 3800, 3800)
    x, y = np.meshgrid(4250000 + sp + np.arange(3800) + .5, 2700000 - ze - np.arange(3800) - .5)
    gx, gy = nach_gk.transform(x, y)
    for art, fkt in (("dgm", boden), ("dom", oberflaeche)):
        with rasterio.open(ordner / f"{art}_2650000_4250000.tif", "w", driver="GTiff", width=50000, height=50000,
                           count=1, dtype="float32", crs="EPSG:3035", transform=from_origin(4250000, 2700000, 1, 1),
                           tiled=True, sparse_ok=True, nodata=-9999, compress="deflate") as z:
            z.write(fkt(gx, gy).astype("float32"), 1, window=f)
    gst = [box(X0 + i * 100, Y0 + j * 100, X0 + i * 100 + 100, Y0 + j * 100 + 100) for i in range(10) for j in range(6)]
    nfl = [affinity.rotate(box(x - b/2, y - t/2, x + b/2, y + t/2), w) for x, y, b, t, w in haeuser]
    gpd.GeoDataFrame({"KG": "92119", "GNR": [f"{i}/1" for i in range(60)]}, geometry=gst, crs=31254).to_file(ordner / "92119GST_V2.shp")
    gpd.GeoDataFrame({"KG": ["92119"] * len(nfl), "NS": [41] * len(nfl)}, geometry=nfl, crs=31254).to_file(ordner / "92119NFL_V2.shp")
    innen = io.BytesIO()
    with zipfile.ZipFile(innen, "w") as z:
        for p in ordner.glob("92119*"):
            z.write(p, p.name)
    with zipfile.ZipFile(ordner / "kat.zip", "w") as z:
        z.writestr("92119.zip", innen.getvalue())


def server(ordner):
    class Antwort(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_HEAD(self): self.do_GET()
        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/wms":
                q = parse_qs(u.query)
                w, s, o, n = map(float, q["bbox"][0].split(","))
                px = int(q["width"][0])
                x, y = np.meshgrid(np.linspace(w, o, px), np.linspace(n, s, px))
                r = np.sin(x / 7) * np.sin(y / 9) * 14
                bild = np.dstack([110 + r, 135 + r, 75 + r])
                for hx, hy, b, t, wi in haeuser:
                    if not (w - 15 < hx < o + 15 and s - 15 < hy < n + 15): continue
                    c, si = np.cos(np.radians(wi)), np.sin(np.radians(wi))
                    m = (abs((x-hx)*c + (y-hy)*si) < b/2) & (abs(-(x-hx)*si + (y-hy)*c) < t/2)
                    bild[m] = (165, 85, 60)
                aus = io.BytesIO()
                Image.fromarray(bild.astype("uint8")).save(aus, "JPEG")
                return self.sende(200, aus.getvalue(), "image/jpeg")
            p = ordner / Path(u.path).name
            if not p.exists():
                return self.sende(404, b"", "text/plain")
            gross, bereich = p.stat().st_size, self.headers.get("Range")
            with open(p, "rb") as f:
                if bereich:
                    a, _, e = bereich[6:].partition("-")
                    a, e = int(a), min(int(e or gross - 1), gross - 1)
                    f.seek(a)
                    return self.sende(206, f.read(e - a + 1), "application/octet-stream", f"bytes {a}-{e}/{gross}")
                return self.sende(200, f.read(), "application/octet-stream")
        def sende(self, code, daten, art, bereich=None):
            self.send_response(code)
            self.send_header("Content-Type", art)
            self.send_header("Content-Length", str(len(daten)))
            self.send_header("Accept-Ranges", "bytes")
            if bereich: self.send_header("Content-Range", bereich)
            self.end_headers()
            if self.command != "HEAD": self.wfile.write(daten)
    s = ThreadingHTTPServer(("127.0.0.1", 0), Antwort)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}"


def main():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        ziel = Path(sys.argv[1]) if len(sys.argv) > 1 else t / "web"
        (t / "srv").mkdir()
        erzeuge(t / "srv")
        url = server(t / "srv")
        cfg = json.loads((WURZEL / "config.json").read_text("utf-8"))
        cfg.update(ort="TESTGELÄNDE", tuerme=[], namensnennung="Erfundene Testdaten", luftbild_aufloesung_m=1,
                   quellen={"kataster_zip": url + "/kat.zip", "dgm": url + "/dgm_{n}_{e}.tif",
                            "dom": url + "/dom_{n}_{e}.tif", "luftbild_wms": url + "/wms?x=1", "luftbild_layer": "test"})
        (t / "config.json").write_text(json.dumps(cfg), "utf-8")
        lauf = lambda *a: subprocess.run([sys.executable, *map(str, a)], check=True)
        lauf(WURZEL / "scripts/daten_holen.py", "--config", t / "config.json", "--ziel", t / "data", "--cache", t / "cache")
        lauf(WURZEL / "scripts/karte_bauen.py", "--config", t / "config.json", "--daten", t / "data", "--ziel", ziel)
        k = json.loads((ziel / "karte.json").read_text("utf-8"))
        g = np.frombuffer(gzip.decompress((ziel / "gelaende.bin.gz").read_bytes()), "<u2").reshape(k["zeilen"] * k["kachel"] // k["schritt"] + 1, -1)
        g = (np.cumsum(g.astype("i8"), 1) % 65536) * k["zskala"] + k["zmin"]
        for x, y in [(X0 + 100, Y0 + 100), (X0 + 900, Y0 + 300)]:
            ist = g[round((k["bbox"][3] - y) / k["schritt"]), round((x - k["bbox"][0]) / k["schritt"])]
            assert abs(ist - boden(x, y)) < 1.5, (ist, boden(x, y))
        w = np.frombuffer(gzip.decompress((ziel / "waende.bin.gz").read_bytes()), "<f4").reshape(-1, 14)
        assert len(np.unique(w[:, 12])) == len(haeuser)
        first = w[w[:, 11] == 0][:, 4:6].max(1) - w[w[:, 11] == 0][:, 8]
        assert 7.5 < first.max() < 10, first.max()  # Satteldach: First rund 9 m
        b = np.frombuffer(gzip.decompress((ziel / "baeume.bin.gz").read_bytes()), "<u2").reshape(-1, 6)
        nord = k["bbox"][1] + b[:, 1] / 65535 * (k["bbox"][3] - k["bbox"][1])
        ost = k["bbox"][0] + b[:, 0] / 65535 * (k["bbox"][2] - k["bbox"][0])
        im_wald = (ost > X0 + 690) & (ost < X0 + 1010) & (nord > Y0 - 10) & (nord < Y0 + 610)
        assert im_wald.sum() > 500 and im_wald.mean() > .95, (im_wald.sum(), im_wald.mean())
        print("Test bestanden")


if __name__ == "__main__":
    main()
