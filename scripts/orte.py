"""Orte mit Namen und Infos, Wander- und Radrouten, Straßennamen und Adressen aus OpenStreetMap."""
import json, re

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Point

# (Schlüssel, Wert) -> (Bezeichnung, Kategorie, Wichtigkeit 1..5)
ARTEN = {
    ("place", "village"): ("Ort", "ort", 5), ("place", "neighbourhood"): ("Ortsteil", "ort", 3), ("place", "hamlet"): ("Weiler", "ort", 4),
    ("place", "locality"): ("Flurname", "ort", 1),
    ("amenity", "place_of_worship"): ("Kirche/Kapelle", "kultur", 5), ("landuse", "cemetery"): ("Friedhof", "kultur", 4),
    ("amenity", "grave_yard"): ("Friedhof", "kultur", 4), ("historic", "castle"): ("Burg/Schloss", "kultur", 4),
    ("historic", "wayside_cross"): ("Wegkreuz", "kultur", 1), ("historic", "wayside_shrine"): ("Bildstock", "kultur", 1),
    ("historic", "memorial"): ("Denkmal", "kultur", 2), ("tourism", "artwork"): ("Kunstwerk", "kultur", 2),
    ("tourism", "museum"): ("Museum", "kultur", 4), ("amenity", "library"): ("Bücherei", "kultur", 3),
    ("amenity", "public_bookcase"): ("Offener Bücherschrank", "kultur", 2), ("amenity", "community_centre"): ("Veranstaltung/Treffpunkt", "kultur", 3),
    ("leisure", "playground"): ("Spielplatz", "freizeit", 4), ("leisure", "fitness_station"): ("Parcours-Station", "freizeit", 2),
    ("leisure", "sports_centre"): ("Sportanlage", "freizeit", 4), ("leisure", "pitch"): ("Sportplatz", "freizeit", 2),
    ("leisure", "track"): ("Bahn/Strecke", "freizeit", 2), ("leisure", "park"): ("Park", "freizeit", 3),
    ("leisure", "nature_reserve"): ("Naturschutzgebiet", "freizeit", 2), ("leisure", "horse_riding"): ("Reitanlage", "freizeit", 3),
    ("leisure", "picnic_table"): ("Picknicktisch", "freizeit", 1), ("tourism", "picnic_site"): ("Picknickplatz", "freizeit", 2),
    ("leisure", "firepit"): ("Feuerstelle", "freizeit", 2), ("amenity", "bbq"): ("Grillplatz", "freizeit", 2),
    ("tourism", "viewpoint"): ("Aussichtspunkt", "freizeit", 3), ("tourism", "attraction"): ("Sehenswürdigkeit", "freizeit", 4),
    ("natural", "peak"): ("Gipfel", "freizeit", 3), ("natural", "waterfall"): ("Wasserfall", "freizeit", 3), ("waterway", "waterfall"): ("Wasserfall", "freizeit", 3),
    ("sport", "climbing"): ("Klettern", "freizeit", 3), ("amenity", "shelter"): ("Unterstand", "freizeit", 1),
    ("leisure", "swimming_area"): ("Badeplatz", "freizeit", 3),
    ("amenity", "restaurant"): ("Restaurant", "essen", 4), ("amenity", "cafe"): ("Café", "essen", 4), ("amenity", "bar"): ("Bar", "essen", 3),
    ("amenity", "pub"): ("Lokal", "essen", 3), ("amenity", "fast_food"): ("Imbiss", "essen", 3), ("amenity", "ice_cream"): ("Eis", "essen", 3),
    ("amenity", "biergarten"): ("Gastgarten", "essen", 3), ("craft", "winery"): ("Weingut", "essen", 4), ("craft", "distillery"): ("Brennerei", "essen", 3),
    ("tourism", "hotel"): ("Hotel", "essen", 3), ("tourism", "guest_house"): ("Pension", "essen", 2), ("tourism", "motel"): ("Motel", "essen", 2),
    ("tourism", "chalet"): ("Ferienhaus", "essen", 1), ("tourism", "apartment"): ("Ferienwohnung", "essen", 1),
    ("amenity", "school"): ("Schule", "service", 4), ("amenity", "kindergarten"): ("Kindergarten", "service", 3),
    ("amenity", "townhall"): ("Gemeindeamt", "service", 5), ("amenity", "fire_station"): ("Feuerwehr", "service", 4),
    ("amenity", "police"): ("Polizei", "service", 4), ("amenity", "doctors"): ("Arztpraxis", "service", 3), ("amenity", "dentist"): ("Zahnarzt", "service", 3),
    ("amenity", "pharmacy"): ("Apotheke", "service", 4), ("amenity", "veterinary"): ("Tierarzt", "service", 3),
    ("amenity", "social_facility"): ("Soziale Einrichtung", "service", 3), ("amenity", "nursing_home"): ("Pflegeheim", "service", 3),
    ("emergency", "defibrillator"): ("Defibrillator", "service", 2), ("emergency", "assembly_point"): ("Sammelplatz", "service", 1),
    ("amenity", "bank"): ("Bank", "service", 3), ("amenity", "atm"): ("Bankomat", "service", 2), ("amenity", "post_office"): ("Post", "service", 3),
    ("amenity", "toilets"): ("Öffentliches WC", "service", 2), ("amenity", "drinking_water"): ("Trinkwasser", "service", 1),
    ("amenity", "charging_station"): ("Ladestation", "service", 1), ("amenity", "fuel"): ("Tankstelle", "service", 3),
    ("amenity", "recycling"): ("Altstoffsammlung", "service", 1), ("amenity", "bicycle_repair_station"): ("Radreparatur", "service", 2),
    ("amenity", "parking"): ("Parkplatz", "service", 1),
    ("highway", "bus_stop"): ("Haltestelle", "halt", 2), ("railway", "station"): ("Bahnhof", "halt", 4), ("railway", "halt"): ("Bahnhaltestelle", "halt", 4),
}
SPORT = {"soccer": "Fußball", "tennis": "Tennis", "basketball": "Basketball", "beachvolleyball": "Beachvolleyball", "volleyball": "Volleyball",
         "table_tennis": "Tischtennis", "skateboard": "Skateplatz", "climbing": "Klettern", "swimming": "Schwimmen", "athletics": "Leichtathletik",
         "bmx": "BMX", "cycling": "Rad", "model_aerodrome": "Modellflug", "boules": "Boccia", "ice_stock": "Stockschießen", "equestrian": "Reiten",
         "running": "Laufen", "multi": "Mehrzweck", "shooting": "Schießen", "golf": "Golf", "exercise": "Fitness", "streetball": "Streetball", "motor": "Motorsport", "karting": "Kart"}
LADEN = {"supermarket": "Supermarkt", "bakery": "Bäckerei", "butcher": "Metzgerei", "farm": "Hofladen", "wine": "Weinhandel", "hairdresser": "Friseur",
         "car": "Autohaus", "car_repair": "Autowerkstatt", "bicycle": "Fahrradgeschäft", "clothes": "Bekleidung", "florist": "Blumen", "convenience": "Laden",
         "garden_centre": "Gärtnerei", "optician": "Optiker", "books": "Bücher", "deli": "Feinkost", "greengrocer": "Obst & Gemüse", "sports": "Sportgeschäft",
         "toys": "Spielwaren", "beauty": "Kosmetik", "kitchen": "Küchen", "tyres": "Reifen", "paint": "Farben"}
KUECHE = {"italian": "italienisch", "pizza": "Pizza", "regional": "regional", "austrian": "österreichisch", "buschenschank": "Buschenschank", "asian": "asiatisch",
          "chinese": "chinesisch", "kebab": "Kebab", "burger": "Burger", "indian": "indisch", "turkish": "türkisch", "greek": "griechisch", "thai": "thailändisch"}
FARBEN = {"yellow": "#f0c419", "red": "#c8372d", "blue": "#2f6fb0", "green": "#3f8f4f", "white": "#e9e9e4", "black": "#333333", "orange": "#e07f28"}


def zeiten(t):
    """opening_hours lesbar machen (Tage und Monate auf Deutsch)."""
    for a, b in (("PH", "Feiertag"), ("SH", "Ferien"), ("Tu", "Di"), ("We", "Mi"), ("Th", "Do"), ("Su", "So"), ("Mar", "Mär"), ("May", "Mai"),
                 ("Oct", "Okt"), ("Dec", "Dez"), ("off", "geschlossen"), ("closed", "geschlossen"), ("open", "offen")):
        t = re.sub(rf"\b{a}\b", b, t)
    return "rund um die Uhr" if t == "24/7" else t.replace(";", " · ")


def liste(t, tafel):
    return ", ".join(tafel.get(s.strip(), s.strip().replace("_", " ")) for s in t.split(";"))


def kirchen(cfg, daten):
    """Lage aller Kirchen und Kapellen, damit sie keine Wohnhausfenster bekommen."""
    datei = daten / "osm/orte.json"
    if not datei.exists():
        return []
    nach = Transformer.from_crs(4326, cfg["crs"], always_xy=True)
    return [Point(nach.transform(e["lon"], e["lat"])) for e in json.loads(datei.read_text("utf-8"))["elemente"]
            if e.get("tags", {}).get("amenity") == "place_of_worship" and e["tags"].get("religion") == "christian" and "lat" in e]


def baue(cfg, daten, bbox):
    datei = daten / "osm/orte.json"
    if not datei.exists():
        return {"orte": [], "routen": [], "strassen": []}, []
    d = json.loads(datei.read_text("utf-8"))["elemente"]
    nach = Transformer.from_crs(4326, cfg["crs"], always_xy=True)
    rahmen = shapely.box(*bbox)
    orte, routen, adressen = [], [], []
    for e in d:
        t = e.get("tags", {})
        if "strecken" in e:
            art = {"hiking": "Wanderweg", "foot": "Fußweg", "walking": "Fußweg", "bicycle": "Radroute", "mtb": "Mountainbike-Route",
                   "fitness_trail": "Fitnessparcours", "running": "Laufstrecke"}[t["route"]]
            farbe = {"Radroute": "#7a4fa3", "Mountainbike-Route": "#d2622a", "Fitnessparcours": "#1f8f8a", "Laufstrecke": "#1f8f8a"}.get(art)
            symbol = t.get("osmc:symbol", "").split(":")[0]
            if not farbe:
                farbe = FARBEN.get(symbol, "#f0c419")
                art = {"yellow": "Wanderweg (gelb-weiß)", "red": "Bergwanderweg (weiß-rot-weiß)", "blue": "Alpiner Steig (weiß-blau-weiß)"}.get(symbol, art)
            linien = [LineString(np.column_stack(nach.transform([p["lon"] for p in s], [p["lat"] for p in s])))
                      for s in ([q for q in s if q] for s in e["strecken"]) if len(s) > 1]
            g = shapely.line_merge(shapely.union_all(linien)).intersection(rahmen) if linien else None
            teile = [l for l in shapely.get_parts(g) if l.geom_type == "LineString" and l.length > 3] if g else []
            if not teile:
                continue
            info = [["Länge im Ausschnitt", f"{sum(l.length for l in teile) / 1000:.1f} km".replace(".", ",")]]
            for k, b in (("from", "Von"), ("to", "Nach"), ("operator", "Betreuung"), ("description", "Beschreibung")):
                if t.get(k):
                    info.append([b, t[k]])
            name = t.get("name", "").replace("Fitnesspacour", "Fitnessparcours")  # Tippfehler in OSM
            if not name and t.get("ref"):
                name = f"{art} {t['ref']}"
            routen.append({"n": name, "a": art, "f": farbe, "i": info, "u": t.get("website", ""),
                           "l": [np.round(np.asarray(l.simplify(.4).coords) - [bbox[0], bbox[1]], 1).tolist() for l in teile]})
            continue
        if "lat" not in e:
            continue
        x, y = nach.transform(e["lon"], e["lat"])
        if not rahmen.contains(Point(x, y)):
            continue
        ort = [round(x - bbox[0], 1), round(y - bbox[1], 1)]
        strasse = t.get("addr:street") or t.get("addr:place")
        if t.get("addr:housenumber") and strasse:
            adressen.append([f"{strasse} {t['addr:housenumber']}", t.get("addr:city", ""), *ort])
        if t.get("access") in ("private", "no") or t.get("disused") == "yes":
            continue
        art = next(((v, k) for k, v in ARTEN.items() if t.get(k[0]) == k[1]), None)
        if t.get("tourism") == "information":
            if t.get("information") == "guidepost" and t.get("name"):
                art = (("Wegweiser", "wege", 1), None)
            elif t.get("information") in ("board", "map") and t.get("name"):
                art = (("Infotafel", "wege", 1), None)
        if art is None:
            if t.get("shop") and t.get("name"):
                art = ((LADEN.get(t["shop"], "Geschäft"), "essen", 3 if t["shop"] in ("supermarket", "bakery", "butcher", "farm", "wine") else 1), None)
            elif t.get("name") and (t.get("craft") or t.get("office") or t.get("man_made") == "works"):
                art = (("Betrieb", "betrieb", 1), None)
        if art is None:
            continue
        (was, kat, wichtig), schl = art
        name = t.get("name", "")
        if schl == ("amenity", "parking") and not name and int(re.sub(r"\D", "", t.get("capacity", "")) or 0) < 25:
            continue
        if schl == ("sport", "climbing") and t.get("alt_name"):
            name = "Klettergarten " + t["alt_name"].replace(":", " –")
        info = []
        if schl == ("leisure", "fitness_station"):
            nr = t.get("ref", "")
            m = re.match(r"(\w)\s*\((Aufwärm|Dehn)", nr)  # "A (Dehnen)" -> "Dehnen A"
            nr = f"{'Aufwärmen' if m[2] == 'Aufwärm' else 'Dehnen'} {m[1]}" if m else nr
            name = f"{nr}: {t['description']}" if nr and t.get("description") else t.get("description", "")
        if schl == ("amenity", "place_of_worship"):
            was = {"muslim": "Gebetsstätte"}.get(t.get("religion"), "Kapelle" if "apelle" in name or t.get("place_of_worship") in ("chapel", "wayside_chapel") else "Kirche")
            glaube = {"catholic": "katholisch", "roman_catholic": "römisch-katholisch", "protestant": "evangelisch", "shia": "alevitisch" if "levit" in name else "schiitisch"}.get(t.get("denomination"))
            if glaube:
                info.append(["Konfession", glaube])
        if t.get("sport") and schl != ("leisure", "fitness_station"):
            sport = liste(t["sport"], SPORT)
            info.append(["Sport", sport])
            if schl == ("leisure", "pitch") and not name:
                was = {"Fußball": "Fußballplatz", "Tennis": "Tennisplatz", "Basketball": "Basketballplatz", "Beachvolleyball": "Beachvolleyballplatz",
                       "Tischtennis": "Tischtennistisch"}.get(sport, was)
        if t.get("cuisine"):
            info.append(["Küche", liste(t["cuisine"], KUECHE)])
            if "buschenschank" in t["cuisine"]:
                was = "Buschenschank"
        if t.get("population"):
            info.append(["Einwohner", f"{int(t['population']):,}".replace(",", ".") + (f" ({t['population:date'][:4]})" if t.get("population:date") else "")])
        if t.get("ele"):
            info.append(["Seehöhe", f"{t['ele']} m"])
        if t.get("opening_hours"):
            info.append(["Öffnungszeiten", zeiten(t["opening_hours"])])
        if t.get("addr:housenumber") and strasse:
            info.append(["Adresse", f"{strasse} {t['addr:housenumber']}, {t.get('addr:postcode', '')} {t.get('addr:city', '')}".strip(", ")])
        tel = t.get("phone") or t.get("contact:phone")
        if tel:
            info.append(["Telefon", tel.split(";")[0].strip()])
        if t.get("climbing:grade:uiaa:min"):
            info.append(["Schwierigkeit", f"UIAA {t['climbing:grade:uiaa:min']} bis {t.get('climbing:grade:uiaa:max', '?')}"])
        for k, b, werte in (("wheelchair", "Rollstuhl", {"yes": "zugänglich", "limited": "eingeschränkt", "no": "nicht zugänglich"}),
                            ("capacity", "Plätze", None), ("inscription", "Inschrift", None), ("defibrillator:location", "Standort", None)):
            if t.get(k) and (werte is None or t[k] in werte):
                info.append([b, werte[t[k]] if werte else t[k]])
        if t.get("description") and schl != ("leisure", "fitness_station"):
            info.append(["Hinweis", t["description"]])
        url = t.get("website") or t.get("contact:website") or ""
        if not url and t.get("wikipedia", "").startswith("de:"):
            url = "https://de.wikipedia.org/wiki/" + t["wikipedia"][3:].replace(" ", "_")
        orte.append({"n": name, "a": was, "k": kat, "p": wichtig + (0 if name else -1.5), "x": ort[0], "y": ort[1], "i": info,
                     "u": url if re.match(r"https?://", url) else ""})
    # Doppelte (Punkt und Fläche, beide Seiten einer Haltestelle) zusammenlegen
    orte.sort(key=lambda o: (-len(o["i"]), o["n"]))
    gut = []
    for o in orte:
        nah = 110 if o["k"] == "halt" else 70 if o["n"] else 12
        if any(o["n"] == g["n"] and (o["a"] == g["a"] or (o["n"] and o["k"] == g["k"])) and np.hypot(o["x"] - g["x"], o["y"] - g["y"]) < nah for g in gut):
            continue
        gut.append(o)
    # Straßennamen: längstes zusammenhängendes Stück, Schrift folgt später im Viewer der Straße
    strassen = {}
    for e in json.loads((daten / "osm/osm.json").read_text("utf-8"))["elemente"]:
        t = e.get("tags", {})
        if e["type"] == "way" and t.get("highway") and t.get("name"):
            l = LineString(np.column_stack(nach.transform([p["lon"] for p in e["geometry"]], [p["lat"] for p in e["geometry"]])))
            strassen.setdefault(t["name"], []).append(l)
    namen = []
    for name, ls in strassen.items():
        g = shapely.line_merge(shapely.union_all(ls)).intersection(rahmen)
        for l in sorted((q for q in shapely.get_parts(g) if q.geom_type == "LineString"), key=lambda q: -q.length)[:4]:
            if l.length < 45:
                continue
            for m in np.arange(min(110, l.length / 2), l.length, 260):
                p = l.interpolate(m)
                namen.append([name, round(p.x - bbox[0], 1), round(p.y - bbox[1], 1), round(l.length)])
    adressen = sorted({tuple(a) for a in adressen})
    print(f"Orte: {len(gut)}, Routen: {len(routen)}, Straßen: {len(strassen)}, Adressen: {len(adressen)}")
    return {"orte": gut, "routen": routen, "strassen": namen}, adressen
