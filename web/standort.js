// Live-Standort: Punkt, Genauigkeitskreis und Blickrichtung. Die Position bleibt im Browser.
import * as THREE from 'three';

const BLAU = 0x1a73e8;

export function machStandort({ K, B, H, hoehe, kamera, steuer, flieg, neu, knopf, meldung }) {
  const gruppe = new THREE.Group();
  gruppe.visible = false;
  const flach = o => new THREE.MeshBasicMaterial({ color: BLAU, transparent: true, opacity: o, depthTest: false, depthWrite: false, side: THREE.DoubleSide, fog: false });
  const mesh = (geo, mat, ordnung) => { const m = new THREE.Mesh(geo, mat); m.renderOrder = ordnung; m.frustumCulled = false; gruppe.add(m); return m; };

  // Genauigkeitskreis, legt sich auf das Gelände
  const RINGE = 8, TEILE = 48, kp = new Float32Array((RINGE * TEILE + 1) * 3), ki = [];
  for (let t = 0; t < TEILE; t++) {
    const u = (t + 1) % TEILE;
    ki.push(0, 1 + t, 1 + u);
    for (let r = 0; r < RINGE - 1; r++) {
      const a = 1 + r * TEILE + t, b = 1 + r * TEILE + u;
      ki.push(a, a + TEILE, b, b, a + TEILE, b + TEILE);
    }
  }
  const kg = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(kp, 3));
  kg.setIndex(ki);
  mesh(kg, flach(.16), 50);

  // Blickrichtung: Fächer nach Norden (-z), wird gedreht
  const f = new THREE.Shape().moveTo(0, 0).absarc(0, 0, 1, Math.PI / 2 - .5, Math.PI / 2 + .5, false).lineTo(0, 0);
  const kegel = mesh(new THREE.ShapeGeometry(f, 12).rotateX(-Math.PI / 2), flach(.5), 51);
  kegel.visible = false;

  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const z = c.getContext('2d');
  for (const [r, farbe] of [[30, 'rgb(0 0 0 / .25)'], [27, '#fff'], [19, '#1a73e8']]) { z.fillStyle = farbe; z.beginPath(); z.arc(32, 32, r, 0, 7); z.fill(); }
  const bild = new THREE.CanvasTexture(c);
  bild.colorSpace = THREE.SRGBColorSpace;
  const punkt = new THREE.Sprite(new THREE.SpriteMaterial({ map: bild, depthTest: false, depthWrite: false, sizeAttenuation: false, fog: false }));
  punkt.renderOrder = 52;
  gruppe.add(punkt);

  let wache = null, folge = false, erste = true, ort = null, soll = null, genau = 0, richtung = null, kompass = false, zeit;

  const sage = (text, dauer = 6000) => {
    clearTimeout(zeit);
    meldung.textContent = text; meldung.hidden = !text;
    if (text && dauer) zeit = setTimeout(() => { meldung.hidden = true; }, dauer);
  };
  const zeigeKnopf = () => {
    const an = wache !== null;
    knopf.classList.toggle('an', an);
    knopf.classList.toggle('folgt', an && folge);
    knopf.classList.toggle('sucht', an && !soll);
    knopf.setAttribute('aria-pressed', an);
    knopf.setAttribute('aria-label', !an ? 'Meinen Standort zeigen' : folge ? 'Standort ausschalten' : 'Karte auf meinen Standort setzen');
  };

  const lege = () => {
    const [x, y] = ort, setze = (i, px, py) => { kp[i * 3] = px; kp[i * 3 + 1] = hoehe(px, py) + .6; kp[i * 3 + 2] = -py; };
    setze(0, x, y);
    for (let r = 0; r < RINGE; r++) for (let t = 0; t < TEILE; t++) {
      const w = t / TEILE * 2 * Math.PI, d = genau * (r + 1) / RINGE;
      setze(1 + r * TEILE + t, x + Math.cos(w) * d, y + Math.sin(w) * d);
    }
    kg.attributes.position.needsUpdate = true;
    punkt.position.set(x, hoehe(x, y) + 1.2, -y);
    kegel.position.copy(punkt.position);
  };

  // WGS84 -> Kartenmeter über das beim Bau angepasste Polynom
  const nachKarte = (laenge, breite) => {
    const l = laenge - K.grad.l0, b = breite - K.grad.b0, t = [1, l, b, l * l, l * b, b * b];
    return [K.grad.x, K.grad.y].map(p => p.reduce((s, q, i) => s + q * t[i], 0));
  };

  const neuePosition = ({ coords: o }) => {
    const [x, y] = nachKarte(o.longitude, o.latitude);
    if (!(x >= 0 && x <= B && y >= 0 && y <= H)) {
      const weg = Math.hypot(Math.max(0, -x, x - B), Math.max(0, -y, y - H)) / 1000;
      soll = ort = null; gruppe.visible = false; erste = true;
      sage(weg < 30 ? `Du bist ${weg < 1 ? 'knapp' : 'rund ' + Math.round(weg) + ' km'} außerhalb der Karte. Der Punkt erscheint, sobald du im Gebiet bist.`
        : 'Du bist weit außerhalb der Karte.');
      zeigeKnopf(); neu();
      return;
    }
    soll = [x, y]; genau = Math.min(500, Math.max(2, o.accuracy));
    if (!kompass && o.speed > 1 && Number.isFinite(o.heading)) richtung = o.heading;
    gruppe.visible = true;
    if (!ort) { ort = [...soll]; }
    lege();
    if (erste) {
      erste = false;
      sage(genau > 60 ? `Standort noch ungenau (etwa ${Math.round(genau)} m).` : '');
      if (folge) flieg(x, y, Math.max(140, Math.min(900, genau * 5)));
    }
    zeigeKnopf(); neu();
  };
  const fehler = e => {
    if (e.code === 1) { aus(); sage('Kein Zugriff auf den Standort. Bitte in den Browser-Einstellungen für diese Seite erlauben.', 9000); }
    else if (!soll) sage('Standort wird noch gesucht. Im Freien geht es schneller.');
  };

  const drehung = e => {
    let w = null;
    if (Number.isFinite(e.webkitCompassHeading)) w = e.webkitCompassHeading;
    else if (e.absolute && e.alpha !== null) {
      // Blickrichtung aus der Lage im Raum, damit sie auch bei aufrecht gehaltenem Handy stimmt
      const r = Math.PI / 180, a = e.alpha * r, b = e.beta * r, g = e.gamma * r;
      const steil = Math.abs(Math.cos(b) * Math.cos(g)) < .7;
      const x = steil ? -(Math.cos(a) * Math.sin(g) + Math.sin(a) * Math.sin(b) * Math.cos(g)) : -Math.sin(a) * Math.cos(b);
      const y = steil ? -(Math.sin(a) * Math.sin(g) - Math.cos(a) * Math.sin(b) * Math.cos(g)) : Math.cos(a) * Math.cos(b);
      w = Math.atan2(x, y) / r;
      if (steil) w -= screen.orientation?.angle ?? 0; // wird unten wieder addiert: die Kamerarichtung hängt nicht vom Hochformat ab
    }
    if (w === null) return;
    w += screen.orientation?.angle ?? 0;
    kompass = true;
    const d = ((w - (richtung ?? w)) % 360 + 540) % 360 - 180;
    if (richtung !== null && Math.abs(d) < 1.5) return;
    richtung = (richtung ?? w) + d * .3;
    if (gruppe.visible) neu();
  };
  const ART = 'ondeviceorientationabsolute' in window ? 'deviceorientationabsolute' : 'deviceorientation';

  function aus() {
    if (wache !== null) navigator.geolocation.clearWatch(wache);
    removeEventListener(ART, drehung);
    wache = null; folge = false; soll = ort = richtung = null; kompass = false; gruppe.visible = false;
    sage(''); zeigeKnopf(); neu();
  }
  const an = () => {
    if (!navigator.geolocation) return sage('Dieser Browser kann den Standort nicht bestimmen.');
    folge = true; erste = true;
    // iPhone: Kompass braucht eine eigene Erlaubnis und muss direkt beim Tippen angefragt werden
    const frage = window.DeviceOrientationEvent?.requestPermission;
    addEventListener(ART, drehung); // ohne Erlaubnis kommen einfach keine Werte
    if (frage) frage.call(DeviceOrientationEvent).catch(() => {});
    wache = navigator.geolocation.watchPosition(neuePosition, fehler, { enableHighAccuracy: true, maximumAge: 2000, timeout: 20000 });
    sage('Standort wird gesucht …', 0);
    zeigeKnopf();
  };
  knopf.addEventListener('click', () => {
    if (wache === null) an();
    else if (!folge && soll) { folge = true; flieg(...soll, Math.min(400, Math.max(60, kamera.position.distanceTo(steuer.target)))); zeigeKnopf(); }
    else aus();
  });
  // Wer die Karte wegschiebt, will sich umsehen: nicht mehr nachführen. Drehen und Zoomen stören nicht.
  steuer.addEventListener('end', () => {
    if (!folge || !ort) return;
    if (Math.hypot(steuer.target.x - ort[0], steuer.target.z + ort[1]) > Math.max(4, kamera.position.distanceTo(steuer.target) * .06)) { folge = false; zeigeKnopf(); }
  });
  zeigeKnopf();
  knopf.hidden = false;

  return {
    gruppe,
    /** anderes Ziel gewählt, zum Beispiel über die Suche */
    loslassen() { if (folge) { folge = false; zeigeKnopf(); } },
    /** je Bild: weich zur neuen Position gleiten und die Karte mitführen */
    schritt(fliegt) {
      if (!ort || !soll) return;
      const dx = soll[0] - ort[0], dy = soll[1] - ort[1], d = Math.hypot(dx, dy);
      if (d < .05) return;
      const q = d > 200 || d < .2 ? 1 : .08;
      ort = [ort[0] + dx * q, ort[1] + dy * q];
      if (folge && !fliegt) {
        steuer.target.x += dx * q; kamera.position.x += dx * q;
        steuer.target.z -= dy * q; kamera.position.z -= dy * q;
      }
      lege(); neu();
    },
    /** gleich große Darstellung in jeder Entfernung */
    zeichne() {
      if (!gruppe.visible) return;
      const px = 2 * Math.tan(kamera.fov * Math.PI / 360) / innerHeight;
      punkt.scale.setScalar(px * 28);
      kegel.visible = richtung !== null;
      if (kegel.visible) { kegel.rotation.y = -richtung * Math.PI / 180; kegel.scale.setScalar(px * 52 * kamera.position.distanceTo(punkt.position)); }
    },
  };
}
