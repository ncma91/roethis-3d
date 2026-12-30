// Kleinteile: Autos, Zäune, Hecken, Reben, Pools, Straßenmöbel, Leitungen.
import * as THREE from 'three';

// --- Baukasten: Teile zu einer Geometrie mit Eckfarben verschmelzen. Farbe null = Instanzfarbe (z. B. Autolack) ---
export class Bau {
  constructor() { this.p = []; this.n = []; this.c = []; this.l = []; }
  nimm(g, farbe, m) {
    if (m) g.applyMatrix4(m);
    const q = g.index ? g.toNonIndexed() : g, c = new THREE.Color(farbe ?? 0xffffff);
    this.p.push(...q.attributes.position.array); this.n.push(...q.attributes.normal.array);
    for (let i = 0; i < q.attributes.position.count; i++) { this.c.push(c.r, c.g, c.b); this.l.push(farbe == null ? 1 : 0); }
    return this;
  }
  kasten(b, h, t, x, y, z, farbe, ry = 0, rz = 0) {
    return this.nimm(new THREE.BoxGeometry(b, h, t), farbe,
      new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(0, ry, rz)).setPosition(x, y + h / 2, z));
  }
  rohr(r1, r2, h, x, y, z, farbe, ecken = 6) {
    return this.nimm(new THREE.CylinderGeometry(r2, r1, h, ecken), farbe, new THREE.Matrix4().makeTranslation(x, y + h / 2, z));
  }
  stab(a, b, r, farbe) {
    const u = new THREE.Vector3(...a), v = new THREE.Vector3(...b), d = v.clone().sub(u), l = d.length();
    const m = new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize()));
    return this.nimm(new THREE.BoxGeometry(r * 2, l, r * 2), farbe, m.setPosition(u.add(v).multiplyScalar(.5)));
  }
  fertig() {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.p, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(this.n, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(this.c, 3));
    g.setAttribute('lack', new THREE.Float32BufferAttribute(this.l, 1));
    return g;
  }
}

// Karosserie: Querschnitte entlang der Länge (x, Unterkante, Oberkante, halbe Breite unten, oben)
function huelle(bau, schnitte, farbe) {
  const p = [], quad = (a, b, c, d) => p.push(...a, ...b, ...c, ...a, ...c, ...d);
  const ecken = ([x, u, o, b, t]) => [[x, u, -b], [x, o, -t], [x, o, t], [x, u, b]];
  for (let i = 0; i + 1 < schnitte.length; i++) {
    const a = ecken(schnitte[i]), b = ecken(schnitte[i + 1]);
    for (let k = 0; k < 3; k++) quad(a[k], a[k + 1], b[k + 1], b[k]);
  }
  const v = ecken(schnitte[0]), h = ecken(schnitte.at(-1));
  quad(v[3], v[2], v[1], v[0]); quad(h[0], h[1], h[2], h[3]);
  const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
  g.computeVertexNormals();
  bau.nimm(g, farbe);
}
const GLAS = 0x1b232b, REIFEN = 0x17181a;
function raeder(b, xs, r, spur) {
  for (const x of xs) for (const s of [-1, 1]) {
    const m = new THREE.Matrix4().makeRotationX(Math.PI / 2).setPosition(x, r, s * spur);
    b.nimm(new THREE.CylinderGeometry(r, r, .2, 10), REIFEN, m);
    b.nimm(new THREE.CylinderGeometry(r * .58, r * .58, .22, 8), 0x9a9da1, m);
  }
}
// Einheitsmaße: 4,4 m lang, 1,8 m breit; wird je Fahrzeug auf die gemessene Länge gestreckt
function pkw(kombi) {
  const b = new Bau(), heck = kombi ? -2.1 : -1.75;
  huelle(b, [[-2.2, .35, .82, .8, .74], [-2.05, .22, .95, .88, .82], [-.9, .2, .97, .9, .84], [.85, .2, .93, .9, .84], [1.9, .22, .74, .86, .76], [2.2, .32, .62, .74, .66]], null);
  huelle(b, [[heck, .9, .95, .82, .8], [heck + (kombi ? .25 : .75), .9, 1.42, .82, .62], [.25, .9, 1.45, .82, .62], [1.05, .88, .93, .82, .78]], GLAS);
  huelle(b, [[heck + (kombi ? .22 : .72), 1.4, 1.46, .64, .6], [-.3, 1.42, 1.51, .66, .6], [.3, 1.42, 1.48, .64, .58]], null);
  raeder(b, [-1.35, 1.38], .32, .82);
  b.kasten(.06, .12, .35, 2.13, .55, .52, 0xe9ecee).kasten(.06, .12, .35, 2.13, .55, -.52, 0xe9ecee);
  b.kasten(.06, .14, .28, -2.17, .66, .58, 0x8c1a16).kasten(.06, .14, .28, -2.17, .66, -.58, 0x8c1a16);
  return b.fertig();
}
function bus() {
  const b = new Bau();
  huelle(b, [[-2.2, .3, 1.85, .88, .8], [.95, .25, 1.9, .9, .82], [1.55, .25, 1.12, .9, .82], [2.2, .3, .85, .8, .74]], null);
  huelle(b, [[.98, 1.12, 1.82, .84, .8], [1.5, 1.08, 1.14, .86, .8]], GLAS);
  b.kasten(.75, .5, 1.78, .5, 1.18, 0, GLAS);
  raeder(b, [-1.35, 1.4], .34, .82);
  return b.fertig();
}
function lkw() { // 9 m lang, 2,4 m breit
  const b = new Bau();
  b.kasten(6.6, 2.5, 2.4, -1.15, .95, 0, 0xdfe0dd).kasten(8.6, .3, 1, -.1, .6, 0, 0x33363a);
  huelle(b, [[2.4, .5, 2.7, 1.2, 1.15], [3.9, .5, 2.7, 1.2, 1.12], [4.45, .5, 1.5, 1.18, 1.12], [4.5, .5, 1.4, 1.1, 1.05]], null);
  b.kasten(.5, .75, 2.1, 4.0, 1.6, 0, GLAS, 0, .2);
  raeder(b, [-3.4, -2.3, 3.3], .48, 1.0);
  return b.fertig();
}

const HOLZ = 0x7d6248, STAHL = 0x8d9296, DUNKEL = 0x3c4246;
// Vorderseite zeigt nach -z (Norden bei Richtung 0)
const MODELLE = {
  bench: b => { for (const z of [-.14, 0, .14]) b.kasten(1.6, .04, .11, 0, .43, z, HOLZ); for (const y of [.58, .74]) b.kasten(1.6, .11, .03, 0, y, .24, HOLZ); for (const x of [-.6, .6]) b.kasten(.06, .43, .4, x, 0, 0, DUNKEL).kasten(.05, .85, .04, x, 0, .26, DUNKEL); },
  waste_basket: b => b.rohr(.2, .23, .6, 0, .3, 0, 0x4d5a4c, 8).rohr(.03, .03, 1, 0, 0, .22, STAHL, 5),
  fire_hydrant: b => b.rohr(.11, .11, .75, 0, 0, 0, 0xb3221b, 8).rohr(.14, .05, .16, 0, .75, 0, 0xb3221b, 8).kasten(.42, .1, .1, 0, .52, 0, 0xb3221b),
  post_box: b => b.kasten(.45, .65, .32, 0, .75, 0, 0xf2c100).kasten(.08, .75, .08, 0, 0, 0, DUNKEL).kasten(.3, .04, .02, 0, 1.2, -.165, 0x222222),
  bus_stop: b => b.rohr(.04, .04, 2.7, 0, 0, 0, STAHL).kasten(.45, .45, .04, 0, 2.25, 0, 0x2a6a43).kasten(.32, .5, .04, 0, 1.2, 0, 0xe7e7e2),
  information: b => b.rohr(.04, .04, 2.4, 0, 0, 0, STAHL).kasten(.75, .15, .03, .36, 2.15, 0, 0xf2c100).kasten(.75, .15, .03, .36, 1.95, 0, 0xf2c100),
  drinking_water: b => b.kasten(1.7, .55, .75, 0, 0, 0, 0x938c80).kasten(1.45, .02, .52, 0, .545, 0, 0x4b7480).kasten(.28, 1.25, .28, 0, 0, .45, 0x938c80).kasten(.05, .05, .4, 0, .95, .2, DUNKEL),
  fountain: b => b.rohr(1.5, 1.5, .55, 0, 0, 0, 0x938c80, 8).rohr(1.3, 1.3, .02, 0, .54, 0, 0x4b7480, 8).rohr(.2, .15, 1.5, 0, 0, 0, 0x938c80, 8),
  wayside_cross: b => b.kasten(.7, .5, .6, 0, 0, 0, 0x938c80).kasten(.13, 2.6, .1, 0, .5, 0, 0x4c3828).kasten(1.05, .13, .1, 0, 2.3, 0, 0x4c3828),
  wayside_shrine: b => b.kasten(1, 2, .8, 0, 0, 0, 0xe9e5da).kasten(.55, .8, .05, 0, .9, -.4, 0x3a3a3a).nimm(new THREE.ConeGeometry(.95, .7, 4), 0x7a4032, new THREE.Matrix4().makeRotationY(.785).setPosition(0, 2.35, 0)),
  recycling: b => { for (const [x, f] of [[-1.5, 0x3a7a46], [0, 0xe3e3df], [1.5, 0x35588c]]) b.kasten(1.3, 1.5, 1.2, x, .05, 0, f); },
  pole: b => b.rohr(.15, .11, 9, 0, 0, 0, 0x6b5745, 7).kasten(1.7, .12, .12, 0, 8.4, 0, 0x5a4a3c),
  mast: b => b.rohr(.3, .12, 22, 0, 0, 0, STAHL, 8),
  street_lamp: b => b.rohr(.07, .045, 6, 0, 0, 0, DUNKEL).stab([0, 6, 0], [0, 6.15, -1], .03, DUNKEL).kasten(.22, .08, .6, 0, 6.08, -1.1, 0xb9bdc0),
  swing: b => { for (const x of [-1.5, 1.5]) b.stab([x, 0, -.8], [x, 2.2, 0], .05, HOLZ).stab([x, 0, .8], [x, 2.2, 0], .05, HOLZ); b.stab([-1.5, 2.2, 0], [1.5, 2.2, 0], .05, HOLZ); for (const x of [-.6, .6]) b.kasten(.45, .04, .2, x, .45, 0, 0xb3221b).stab([x - .2, .47, 0], [x - .2, 2.2, 0], .012, STAHL).stab([x + .2, .47, 0], [x + .2, 2.2, 0], .012, STAHL); },
  slide: b => { b.stab([-.25, 1.7, .6], [-.25, .3, -1.6], .04, 0xd8892b).stab([.25, 1.7, .6], [.25, .3, -1.6], .04, 0xd8892b); const m = new THREE.Matrix4().makeRotationX(-.57).setPosition(0, 1, -.5); b.nimm(new THREE.BoxGeometry(.5, .03, 2.6), STAHL, m); for (const x of [-.25, .25]) b.stab([x, 0, .9], [x, 2.3, .6], .04, HOLZ); },
  tower: b => { // Gittermast, Leitung läuft in z-Richtung
    const h = 30, br = y => 2.3 * (1 - y / h) + .45;
    for (const [sx, sz] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) b.stab([sx * br(0), 0, sz * br(0)], [sx * br(h), h, sz * br(h)], .09, STAHL);
    for (let y = 0; y < h - 3; y += 3.3) { const a = br(y), c = br(y + 3.3); for (const s of [-1, 1]) b.stab([-a, y, s * a], [c, y + 3.3, s * c], .045, STAHL).stab([a, y, s * a], [-c, y + 3.3, s * c], .045, STAHL).stab([s * a, y, -a], [s * c, y + 3.3, c], .045, STAHL).stab([s * a, y, a], [s * c, y + 3.3, -c], .045, STAHL); }
    for (const [y, w] of [[19, 5], [23.5, 6.5], [28, 4.5]]) b.kasten(w * 2, .25, .5, 0, y, 0, STAHL);
  },
};
MODELLE.basketswing = MODELLE.swing;

export function machDetails(D, hoehe, handy) {
  const m4 = new THREE.Matrix4(), v = new THREE.Vector3(), c = new THREE.Color(), hsl = {};
  const teile = { autos: new THREE.Group(), zaeune: new THREE.Group(), moebel: new THREE.Group() };
  const uAuge = { value: new THREE.Vector3() };
  const lackMat = new THREE.MeshPhongMaterial({ vertexColors: true, shininess: 60, specular: 0x333333 });
  lackMat.onBeforeCompile = s => { // Instanzfarbe nur auf Lackflächen
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute float lack;')
      .replace('#include <color_vertex>', 'vColor = vec4(1.); vColor.rgb = color.rgb;\n#ifdef USE_INSTANCING_COLOR\nvColor.rgb *= mix(vec3(1.), instanceColor.rgb, lack);\n#endif')
      .replace('varying vec4 vColor', 'varying vec4 vColor');
  };
  const stelle = (gruppe, geo, mat, liste, setze) => {
    // In Kacheln teilen, damit nur Sichtbares gezeichnet wird
    const eimer = new Map();
    for (const e of liste) { const s = `${e.x / 400 | 0}_${e.y / 400 | 0}`; (eimer.get(s) ?? eimer.set(s, []).get(s)).push(e); }
    for (const l of eimer.values()) {
      const im = new THREE.InstancedMesh(geo, mat, l.length);
      l.forEach((e, k) => { setze(e); im.setMatrixAt(k, m4); if (e.farbe) im.setColorAt(k, e.farbe); });
      im.castShadow = im.receiveShadow = true;
      im.computeBoundingSphere();
      gruppe.add(im);
    }
  };

  // --- Autos ---
  const sorten = { pkw: [], kombi: [], bus: [], lkw: [] };
  D.autos.forEach(([x, y, l, b, w, gross, R, G, B, deck = 0], i) => {
    const z = Math.abs(Math.sin(i * 91.7) * 43758.5) % 1;
    const art = gross && l > 6.3 ? 'lkw' : l > 5.6 ? 'bus' : z < .45 ? 'pkw' : 'kombi';
    c.setRGB(R / 255, G / 255, B / 255, THREE.SRGBColorSpace).getHSL(hsl, THREE.SRGBColorSpace);
    // Luftbildfarbe ist oft Dach/Scheibe: kräftigen und in den üblichen Bereich ziehen
    const farbe = new THREE.Color().setHSL(hsl.h, hsl.s > .16 ? Math.min(.75, hsl.s * 1.6) : hsl.s * .4, THREE.MathUtils.clamp((hsl.l - .45) * 1.25 + .45, .05, .9), THREE.SRGBColorSpace);
    sorten[art].push({ x, y, l, deck, w: z * 7 % 1 < .5 ? w : w + Math.PI, farbe });
  });
  const vx = new THREE.Vector3(), vy = new THREE.Vector3(), vz = new THREE.Vector3();
  const setzeAuto = (norm, breite, min, max) => e => {
    const cw = Math.cos(e.w), sw = Math.sin(e.w), L = THREE.MathUtils.clamp(e.l * .93, min, max);
    const h = (a, b) => e.deck ? hoehe(e.x, e.y) + e.deck + .1 : hoehe(e.x + cw * a - sw * b, e.y + sw * a + cw * b);
    vx.set(cw * L, h(L / 2, 0) - h(-L / 2, 0), -sw * L).normalize();
    vz.set(sw * 2, h(0, -1) - h(0, 1), cw * 2).normalize();
    vy.crossVectors(vz, vx).normalize(); vz.crossVectors(vx, vy);
    const s = L / norm, q = breite * (.96 + s * .04);
    m4.makeBasis(vx.multiplyScalar(s), vy.multiplyScalar(q), vz.multiplyScalar(q));
    m4.setPosition(e.x, (h(L / 2, 0) + h(-L / 2, 0)) / 2 + .03, -e.y);
  };
  stelle(teile.autos, pkw(false), lackMat, sorten.pkw, setzeAuto(4.4, 1, 3.6, 4.9));
  stelle(teile.autos, pkw(true), lackMat, sorten.kombi, setzeAuto(4.4, 1.03, 3.7, 4.9));
  stelle(teile.autos, bus(), lackMat, sorten.bus, setzeAuto(4.4, 1.13, 4.9, 6.2));
  stelle(teile.autos, lkw(), lackMat, sorten.lkw, setzeAuto(9, 1, 6, 16));

  // --- Straßenmöbel ---
  const matt = new THREE.MeshLambertMaterial({ vertexColors: true });
  const nachArt = new Map();
  for (const [art, x, y, w, deck = 0] of D.punkte) if (MODELLE[art]) (nachArt.get(art) ?? nachArt.set(art, []).get(art)).push({ x, y, w, deck });
  for (const [art, liste] of nachArt) {
    const b = new Bau(); MODELLE[art](b);
    stelle(teile.moebel, b.fertig(), matt, liste, e => m4.makeRotationY(-e.w * Math.PI / 180).setPosition(e.x, hoehe(e.x, e.y) + e.deck - .03, -e.y));
  }
  // Kamine: Lage und Farbe aus dem Luftbild, Höhe angenommen (knapp über First)
  if (D.kamine?.length) {
    const b = new Bau();
    b.kasten(.62, 1, .62, 0, 0, 0, null).kasten(.74, .05, .74, 0, .93, 0, 0x8b8d8e).kasten(.3, .10, .3, 0, .98, 0, 0x4a4c4e);
    teile.kamine = new THREE.Group();
    stelle(teile.kamine, b.fertig(), lackMat, D.kamine.map(([x, y, z, first, w, R, G, B]) => ({ x, y, z, w, oben: Math.max(z + .9, Math.min(first + .45, z + 1.7)), farbe: new THREE.Color().setRGB(R / 255, G / 255, B / 255, THREE.SRGBColorSpace) })),
      e => { m4.makeRotationY(e.w).scale(v.set(1, e.oben - e.z + .4, 1)).setPosition(e.x, e.z - .4, -e.y); });
  }
  // Leitungen mit Durchhang zwischen den Masten
  const seile = [];
  for (const [gross, p] of D.leitungen) for (let i = 0; i + 1 < p.length; i++) {
    const [x1, y1] = p[i], [x2, y2] = p[i + 1], L = Math.hypot(x2 - x1, y2 - y1);
    if (L < 2) continue;
    const nx = (y2 - y1) / L, ny = -(x2 - x1) / L, z1 = hoehe(x1, y1), z2 = hoehe(x2, y2), n = 14;
    for (const [q, h] of gross ? [[-4.6, 18], [4.6, 18], [-6.1, 22.5], [6.1, 22.5], [-4.1, 27], [4.1, 27], [0, 30]] : [[-.7, 8.55], [0, 9], [.7, 8.55]])
      for (let k = 0; k < n; k++) for (const t of [k / n, (k + 1) / n])
        seile.push(x1 + (x2 - x1) * t + nx * q, z1 + (z2 - z1) * t + h - 4 * t * (1 - t) * L * .03, -(y1 + (y2 - y1) * t + ny * q));
  }
  if (seile.length) teile.moebel.add(new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(seile, 3)),
    new THREE.LineBasicMaterial({ color: 0x3a3f44, transparent: true, opacity: .65 })));
  // Pools
  {
    const p = [];
    for (const ring of D.pools) {
      const k = ring.slice(0, -1).map(([x, y]) => new THREE.Vector2(x, y)), z = Math.max(...k.map(q => hoehe(q.x, q.y))) + .12;
      for (const t of THREE.ShapeUtils.triangulateShape(k, [])) {
        const [a, b, d] = t.map(i => k[i]), dreh = (b.x - a.x) * (d.y - a.y) - (b.y - a.y) * (d.x - a.x) > 0;
        for (const q of dreh ? [a, b, d] : [a, d, b]) p.push(q.x, z, -q.y);
      }
    }
    const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
    g.computeVertexNormals();
    teile.moebel.add(new THREE.Mesh(g, new THREE.MeshPhongMaterial({ color: 0x3fa9bd, shininess: 120, specular: 0x99aaaa, polygonOffset: true, polygonOffsetFactor: -2 })));
  }

  // --- Zäune, Mauern, Hecken, Reben als Bänder entlang des Geländes ---
  const ARTEN = { draht: [0, 0], holz: [1, 0], planke: [2, 0], mauer: [3, .12], hecke: [4, .42], rebe: [5, .17] };
  const eimer = new Map();
  for (const z of D.zaeune) {
    const s = `${z[3][0][0] / 400 | 0}_${z[3][0][1] / 400 | 0}`;
    (eimer.get(s) ?? eimer.set(s, []).get(s)).push(z);
  }
  const zaunMat = new THREE.MeshLambertMaterial({ side: THREE.DoubleSide });
  const zaunTiefe = new THREE.MeshDepthMaterial({ side: THREE.DoubleSide });
  const muster = tiefe => s => {
    s.uniforms.uAuge = uAuge;
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 band; varying vec4 vBand; varying vec3 vOrt;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvBand = band; vOrt = position;');
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
      varying vec4 vBand; varying vec3 vOrt; uniform vec3 uAuge;
      float hz(vec3 p) { p = fract(p * .1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
      float rz(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
        return mix(mix(mix(hz(i), hz(i + vec3(1,0,0)), f.x), mix(hz(i + vec3(0,1,0)), hz(i + vec3(1,1,0)), f.x), f.y),
                   mix(mix(hz(i + vec3(0,0,1)), hz(i + vec3(1,0,1)), f.x), mix(hz(i + vec3(0,1,1)), hz(i + vec3(1,1,1)), f.x), f.y), f.z); }
      float strich(float x, float takt, float breite) { return step(abs(fract(x / takt) - .5) * takt, breite * .5); }`)
      .replace(tiefe ? '#include <alphatest_fragment>' : '#include <color_fragment>', `
      { // vBand: Weg, Höhe, Zaunhöhe, Art
        float u = vBand.x, h = vBand.y, H = vBand.z, a = vBand.w, fern = distance(vOrt, uAuge);
        vec3 farbe = vec3(.5);
        if (a < .5) {
          float pfosten = strich(u, 2.5, .06), draht = max(strich(u + h, .09, .009), strich(u - h, .09, .009));
          float rand = step(H - .04, h);
          if (fern > 22.) draht = step(hz(floor(vOrt * 26.)), .20 * smoothstep(140., 22., fern));
          if (pfosten + draht + rand < .5) discard;
          farbe = vec3(.16, .22, .18);
        } else if (a < 1.5) {
          float latte = strich(u, .14, .095) * step(h, H - .05 + .05 * strich(u, .14, .05)) * step(.06, h);
          float riegel = max(strich(h - .28 + .5, 1., .08), step(abs(h - H + .25), .04)), pfosten = strich(u, 2.2, .1);
          if (fern > 90. ? false : latte + riegel + pfosten < .5) discard;
          farbe = mix(vec3(.20, .135, .085), vec3(.32, .27, .21), hz(vec3(floor(u / 14.), 3., 7.))) * (.8 + .35 * hz(vec3(floor(u / .14), 1., 1.)));
        } else if (a < 2.5) {
          if (h < .4 && strich(u, 2., .1) < .5) discard;
          farbe = vec3(.42, .44, .45) * (.75 + .35 * abs(sin(h * 20.)));
        } else if (a < 3.5) {
          farbe = vec3(.40, .38, .35) * (.8 + .3 * rz(vOrt * 3.)) * (.88 + .12 * rz(vOrt * 11.));
        } else {
          float n = rz(vOrt * 5.) * .55 + rz(vOrt * 13.) * .45;
          bool rebe = a > 4.5;
          float pfahl = rebe ? max(strich(u, 5., .08), strich(u, 1.15, .045) * step(h, .8)) : 0.;
          if (rebe) n = rz(vOrt * 7.) * .6 + rz(vOrt * 19.) * .4;
          if (rebe && pfahl < .5 && (h < .55 || n < mix(.62, .40, smoothstep(.55, .95, h)) + .22 * smoothstep(H - .45, H, h))) discard;
          if (!rebe && h > H - .12 && n < .42) discard;
          farbe = (rebe ? vec3(.10, .155, .045) : vec3(.065, .125, .04)) * (.45 + 1.25 * n) * (.65 + .45 * h / H);
          if (pfahl > .5 && (n < .5 || h < .8)) farbe = vec3(.25, .21, .17);
        }
        ${tiefe ? '' : 'diffuseColor.rgb = farbe;'}
      }${tiefe ? '\n#include <alphatest_fragment>' : ''}`);
  };
  zaunMat.onBeforeCompile = muster(false);
  zaunTiefe.onBeforeCompile = muster(true);
  for (const liste of eimer.values()) {
    const p = [], n = [], b = [];
    const viereck = (e, nr) => { for (const i of [0, 1, 2, 0, 2, 3]) { p.push(...e[i][0]); b.push(...e[i][1]); n.push(...nr); } };
    for (const [art, H, , pkt] of liste) {
      const [nr, dick] = ARTEN[art];
      let u = 0;
      for (let i = 0; i + 1 < pkt.length; i++) {
        const [x1, y1, d1 = 0] = pkt[i], [x2, y2, d2 = 0] = pkt[i + 1], L = Math.hypot(x2 - x1, y2 - y1);
        if (L < .05) continue;
        const nx = (y2 - y1) / L, ny = -(x2 - x1) / L, z1 = hoehe(x1, y1) + d1, z2 = hoehe(x2, y2) + d2;
        const pt = (e, s, h) => [[(e ? x2 : x1) + nx * s, (e ? z2 : z1) + h, -((e ? y2 : y1) + ny * s)], [u + e * L, Math.max(h, 0), H, nr]];
        const tief = -.25;
        if (dick) {
          for (const s of [dick, -dick]) viereck([pt(0, s, tief), pt(1, s, tief), pt(1, s * .85, H), pt(0, s * .85, H)], [nx * Math.sign(s), .25, -ny * Math.sign(s)]);
          viereck([pt(0, dick * .85, H), pt(1, dick * .85, H), pt(1, -dick * .85, H), pt(0, -dick * .85, H)], [0, 1, 0]);
          for (const e of [0, 1]) if ((e ? i + 2 === pkt.length : i === 0)) viereck([pt(e, dick, tief), pt(e, -dick, tief), pt(e, -dick * .85, H), pt(e, dick * .85, H)], [ny * (e ? -1 : 1), 0, -nx * (e ? -1 : 1)]);
        } else viereck([pt(0, 0, tief), pt(1, 0, tief), pt(1, 0, H), pt(0, 0, H)], [nx * .5, .86, -ny * .5]);
        u += L;
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(n, 3));
    g.setAttribute('band', new THREE.Float32BufferAttribute(b, 4));
    const m = new THREE.Mesh(g, zaunMat);
    m.customDepthMaterial = zaunTiefe;
    m.castShadow = m.receiveShadow = true;
    teile.zaeune.add(m);
  }

  // Kleines nur in der Nähe zeichnen
  const reichweite = [[teile.autos, handy ? 900 : 2200], [teile.zaeune, handy ? 600 : 1300], [teile.moebel, handy ? 600 : 1300]];
  teile.blick = kamera => {
    uAuge.value.copy(kamera.position);
    for (const [g, weit] of reichweite) for (const m of g.children) {
      if (m.isLineSegments) continue;
      const k = m.boundingSphere ?? m.geometry.boundingSphere ?? (m.geometry.computeBoundingSphere(), m.geometry.boundingSphere);
      m.visible = v.copy(k.center).distanceTo(kamera.position) - k.radius < weit;
    }
  };
  return teile;
}
