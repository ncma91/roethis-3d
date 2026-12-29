import * as THREE from 'three';
import { MapControls } from './lib/MapControls.js';
import { machBaeume } from './baeume.js?v=lokal';
import { machDetails } from './details.js?v=lokal';
import { machTuerme } from './tuerme.js?v=lokal';
import { machOrte } from './orte.js?v=lokal';

// Versionskennung aus index.html: verhindert, dass alte und neue Dateien aus dem Cache gemischt werden.
const version = new URL(import.meta.url).search;
const $ = id => document.getElementById(id);
const status = $('status');
const handy = matchMedia('(pointer: coarse)').matches;

const hole = async (name, art) => {
  const r = await fetch('data/' + name + version);
  if (!r.ok) throw new Error(`${name}: ${r.status}`);
  if (!name.endsWith('.gz')) return r[art]();
  return new Response(r.body.pipeThrough(new DecompressionStream('gzip')))[art]();
};

start().catch(fehler => {
  console.error(fehler);
  status.hidden = false;
  status.textContent = !document.createElement('canvas').getContext('webgl2')
    ? 'Dieser Browser kann keine 3D-Grafik (WebGL 2) anzeigen. Bitte Hardwarebeschleunigung einschalten oder einen anderen Browser verwenden.'
    : `Die Karte konnte nicht geladen werden. Bitte Seite neu laden. (${fehler.message})`;
});

async function start() {
  let offen = true;
  const K = await hole('karte.json', 'json');
  const [gel, dach, wand, baum] = await Promise.all(
    ['gelaende.bin.gz', 'daecher.bin.gz', 'waende.bin.gz', 'baeume.bin.gz'].map(n => hole(n, 'arrayBuffer')));
  document.title = `${K.ort} in 3D`;
  $('quelle').textContent = K.namensnennung;

  const B = K.bbox[2] - K.bbox[0], H = K.bbox[3] - K.bbox[1];
  const nx = B / K.schritt + 1, ny = H / K.schritt + 1;
  const roh = new Uint16Array(gel);
  const hoeheIJ = (i, j) => roh[Math.min(ny - 1, Math.max(0, j)) * nx + Math.min(nx - 1, Math.max(0, i))] * K.zskala;
  // Kartenkoordinaten: x = Ost, y = Nord ab Südwestecke. Szene: X = Ost, Y = Höhe, Z = -Nord.
  const hoehe = (x, y) => {
    const u = Math.min(nx - 1.001, Math.max(0, x / K.schritt)), v = Math.min(ny - 1.001, Math.max(0, (H - y) / K.schritt));
    const i = u | 0, j = v | 0, a = u - i, b = v - j;
    return (hoeheIJ(i, j) * (1 - a) + hoeheIJ(i + 1, j) * a) * (1 - b) + (hoeheIJ(i, j + 1) * (1 - a) + hoeheIJ(i + 1, j + 1) * a) * b;
  };

  const renderer = new THREE.WebGLRenderer({ canvas: $('karte'), antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  const szene = new THREE.Scene();
  szene.background = new THREE.Color(0xbcd0e0);
  szene.fog = new THREE.Fog(0xbcd0e0, 2500, 9000);
  const kamera = new THREE.PerspectiveCamera(50, 1, 2, 14000);
  const himmel = new THREE.HemisphereLight(0xdfeaf5, 0x8a8b70, 1.7);
  const sonne = new THREE.DirectionalLight(0xfff2dc, 2.4);
  sonne.castShadow = true;
  sonne.shadow.mapSize.setScalar(handy ? 1024 : 2048);
  Object.assign(sonne.shadow.camera, { left: -450, right: 450, top: 450, bottom: -450, near: 10, far: 4000 });
  sonne.shadow.bias = -0.0006; sonne.shadow.normalBias = 1.2;
  szene.add(himmel, sonne, sonne.target);

  // --- Gelände und Dächer: gleiches Luftbild, gleiches Material je Kachel ---
  const stil = { uModus: { value: 0 }, uLinien: { value: 0 }, uMin: { value: K.zmin }, uMax: { value: 0 } };
  let hoechst = 0;
  for (const w of roh) if (w > hoechst) hoechst = w;
  stil.uMax.value = K.zmin + hoechst * K.zskala;
  // Feines Luftbild (10 cm): ein Fenster aus n x n Kacheln wandert mit dem Blick, ringförmig adressiert
  const F = K.fein && renderer.capabilities.maxTextureSize >= 5120 ? K.fein : null, FN = handy ? 3 : 4;
  const fein = { uFein: { value: null }, uFeinPlatz: { value: Array.from({ length: 16 }, () => new THREE.Vector2(-9, -9)) } };
  if (F) {
    const t = new THREE.FramebufferTexture(FN * F.px, FN * F.px);
    Object.assign(t, { colorSpace: THREE.SRGBColorSpace, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter,
      wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, anisotropy: Math.min(8, renderer.capabilities.getMaxAnisotropy()), flipY: false });
    renderer.initTexture(t);
    fein.uFein.value = t;
  }
  const machMaterial = karte => {
    const m = new THREE.MeshLambertMaterial({ map: karte, side: THREE.DoubleSide, shadowSide: THREE.DoubleSide });
    m.onBeforeCompile = s => {
      Object.assign(s.uniforms, stil, F ? fein : {});
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying float vH; varying vec2 vSued;')
        .replace('#include <begin_vertex>', `#include <begin_vertex>\nvH = position.y; vSued = vec2(position.x, position.z + ${H.toFixed(1)});`);
      s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
        varying float vH; varying vec2 vSued; ${F ? `uniform sampler2D uFein; uniform vec2 uFeinPlatz[16];` : ''}
        uniform float uModus, uLinien, uMin, uMax;
        vec3 rampe(float t) {
          vec3 a = vec3(.16,.40,.22), b = vec3(.62,.70,.34), c = vec3(.80,.62,.34), d = vec3(.93,.91,.86);
          return t < .33 ? mix(a, b, t / .33) : t < .66 ? mix(b, c, (t - .33) / .33) : mix(c, d, (t - .66) / .34);
        }`).replace('#include <map_fragment>', `#include <map_fragment>
        ${F ? `{
          vec2 t = vSued / ${F.kachel.toFixed(1)}, id = floor(t), dx = dFdx(t) / ${FN}., dy = dFdy(t) / ${FN}.;
          ivec2 pl = ivec2(mod(id, ${FN}.));
          if (distance(uFeinPlatz[pl.y * ${FN} + pl.x], id) < .1) diffuseColor.rgb = textureGrad(uFein, t / ${FN}., dx, dy).rgb;
        }` : ''}
        if (uModus > .5) diffuseColor.rgb = rampe(clamp(vH / (uMax - uMin), 0., 1.));
        if (uLinien > .5) {
          float h = vH + uMin, f5 = fwidth(h / 10.), f50 = fwidth(h / 50.);
          float l = 1. - smoothstep(0., 1.4, abs(fract(h / 10. - .5) - .5) / f5);
          float L = 1. - smoothstep(0., 2.2, abs(fract(h / 50. - .5) - .5) / f50);
          l *= 1. - smoothstep(.15, .4, f5);
          diffuseColor.rgb = mix(diffuseColor.rgb, uModus > .5 ? vec3(.25,.16,.08) : vec3(1.,.93,.6), max(l * .55, L * .9));
        }`);
    };
    return m;
  };
  const lader = new THREE.TextureLoader();
  const ladeBild = name => lader.loadAsync('data/' + name + version).then(t => {
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    return t;
  });

  const kacheln = [], gelaende = new THREE.Group(), daecher = new THREE.Group();
  szene.add(gelaende, daecher);
  const N = K.kachel / K.schritt;
  const index = new Uint32Array(N * N * 6);
  for (let j = 0, k = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const a = j * (N + 1) + i, c = a + N + 1;
    index.set([a, c, a + 1, a + 1, c, c + 1], k); k += 6;
  }
  const idx = new THREE.BufferAttribute(index, 1);
  for (let r = 0; r < K.zeilen; r++) for (let s = 0; s < K.spalten; s++) {
    const pos = new Float32Array((N + 1) ** 2 * 3), nor = new Float32Array(pos.length), uv = new Float32Array((N + 1) ** 2 * 2);
    const n = new THREE.Vector3();
    for (let j = 0, p = 0; j <= N; j++) for (let i = 0; i <= N; i++, p++) {
      const gi = s * N + i, gj = r * N + j;
      pos.set([gi * K.schritt, hoeheIJ(gi, gj), gj * K.schritt - H], p * 3);
      n.set(hoeheIJ(gi - 1, gj) - hoeheIJ(gi + 1, gj), 2 * K.schritt, hoeheIJ(gi, gj - 1) - hoeheIJ(gi, gj + 1)).normalize();
      nor.set([n.x, n.y, n.z], p * 3);
      uv.set([i / N, 1 - j / N], p * 2);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    g.setIndex(idx);
    const fern = await ladeBild(`fern_${r}_${s}.jpg`);
    const mat = machMaterial(fern);
    const netz = new THREE.Mesh(g, mat);
    netz.receiveShadow = true;
    gelaende.add(netz);
    kacheln.push({ r, s, mat, fern, nah: null, laedt: false, x: (s + .5) * K.kachel, z: (r + .5) * K.kachel - H });

    const e = K.daecher[`${r}_${s}`];
    if (e) {
      const [ab, np] = e;
      const q = new Float32Array(dach, ab, np * 3), dp = new Float32Array(np * 3), du = new Float32Array(np * 2);
      for (let i = 0; i < np; i++) {
        const x = q[i * 3], y = q[i * 3 + 1];
        dp.set([x, q[i * 3 + 2], -y], i * 3);
        du.set([x / K.kachel - s, 1 - ((H - y) / K.kachel - r)], i * 2);
      }
      const dg = new THREE.BufferGeometry();
      dg.setAttribute('position', new THREE.BufferAttribute(dp, 3));
      dg.setAttribute('uv', new THREE.BufferAttribute(du, 2));
      dg.computeVertexNormals();
      const dm = new THREE.Mesh(dg, mat);
      dm.castShadow = dm.receiveShadow = true;
      daecher.add(dm);
    }
    status.textContent = `Karte wird geladen … ${Math.round(kacheln.length / (K.zeilen * K.spalten) * 100)} %`;
  }

  // --- Wände: Lage und Höhe aus den Daten, Farbe und Fenster sind angedeutet ---
  const fenster = { uFenster: { value: 1 } };
  {
    const w = new Float32Array(wand), n = w.length / 14;
    const p = new Float32Array(n * 18), f = new Float32Array(n * 18), nr = new Float32Array(n * 18);
    const a1 = new Float32Array(n * 24), a2 = new Float32Array(n * 24), c = new THREE.Color();
    const putz = [0xf1ede3, 0xe9e4d8, 0xf5f3ee, 0xe8dcc0, 0xdcd9d2, 0xeadfcf, 0xd9d2c4, 0xf0e6cf];
    const holztoene = [0x7d6a58, 0x6a5b4e, 0x95826d, 0x8a857c];
    const zufall = (id, k) => Math.abs(Math.sin(id * 78.233 + k * 37.719) * 43758.5453) % 1;
    for (let i = 0; i < n; i++) {
      const [x1, y1, x2, y2, o1, o2, u1, u2, basis, versatz, lang, art, id, flaeche] = w.subarray(i * 14, i * 14 + 14);
      const L = Math.hypot(x2 - x1, y2 - y1) || 1, tief = art === 0 ? .8 : 0;
      p.set([x1, u1 - tief, -y1, x2, u2 - tief, -y2, x2, o2, -y2, x1, u1 - tief, -y1, x2, o2, -y2, x1, o1, -y1], i * 18);
      const kirche = flaeche > 9e5, klein = flaeche < 45, halle = flaeche > 700;
      const z = zufall(id, 1);
      if (art === 1) c.setHex(0x5b4a3c);
      else if (art === 3) c.setHex(0xa3a199);
      else if (klein ? z < .5 : z < .08 && flaeche < 350) c.setHex(holztoene[zufall(id, 2) * 4 | 0]);
      else if (kirche) c.setHex(0xf0ece0);
      else c.setHex(putz[zufall(id, 2) * 8 | 0]);
      if (art === 2) c.multiplyScalar(.9);
      const nx = (y2 - y1) / L, nz = (x2 - x1) / L;
      const typ = art !== 0 || klein ? 0 : kirche ? 3 : halle ? 2 : 1;
      // Bei einem Teil der Wohnhäuser ist das Obergeschoss verschalt, wie in der Gegend üblich
      const verschalt = typ === 1 && flaeche < 350 && z > .8 ? 1 : 0;
      const oben = [0, 0, 1, 0, 1, 1], ende = [0, 1, 1, 0, 1, 0];
      for (let k = 0; k < 6; k++) {
        f.set([c.r, c.g, c.b], i * 18 + k * 3);
        nr.set([nx, 0, nz], i * 18 + k * 3);
        const e = ende[k];
        // a1: Weg entlang der Wand, Wandlänge, Höhe über Sockel, Wandoberkante über Sockel
        a1.set([versatz + e * L, lang, (oben[k] ? (e ? o2 : o1) : (e ? u2 : u1) - tief) - basis, (e ? o2 : o1) - basis], i * 24 + k * 4);
        a2.set([(e ? u2 : u1) - basis, typ, verschalt, zufall(id, 3)], i * 24 + k * 4);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(p, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(nr, 3));
    g.setAttribute('color', new THREE.BufferAttribute(f, 3));
    g.setAttribute('a1', new THREE.BufferAttribute(a1, 4));
    g.setAttribute('a2', new THREE.BufferAttribute(a2, 4));
    const mat = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide, shadowSide: THREE.DoubleSide });
    mat.onBeforeCompile = s => {
      Object.assign(s.uniforms, fenster);
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 a1, a2; varying vec4 vA, vB;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvA = a1; vB = a2;');
      s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
        varying vec4 vA, vB; uniform float uFenster;
        float feld(vec2 p, vec2 halb, vec2 weich) {
          vec2 d = smoothstep(halb + weich, halb - weich, abs(p));
          return d.x * d.y;
        }`).replace('#include <color_fragment>', `#include <color_fragment>
        if (uFenster > .5 && vB.y > -.5) {
          float zufall = floor(vB.w * 997.) / 997.;
          float h = vA.z, u = vA.x, lang = vA.y;
          vec2 px = vec2(fwidth(u), fwidth(h));
          float stock = vB.y > 1.5 ? 3.6 : 2.75;
          // Sockel und verschaltes Obergeschoss
          if (vB.y > .5) diffuseColor.rgb *= mix(1., .72, smoothstep(px.y, -px.y, h - .35));
          if (vB.z > .5) {
            float v = smoothstep(-px.y, px.y, h - stock);
            float fuge = 1. - .22 * smoothstep(.02 + px.x, .02, abs(fract(u / .16) - .5) * .16) * step(px.x, .08);
            diffuseColor.rgb = mix(diffuseColor.rgb, mix(vec3(.17, .125, .09), vec3(.25, .235, .21), zufall) * fuge, v);
          }
          if (vB.y > 2.5) { // Kirche: hohe Rundbogenfenster
            float n = max(1., floor(lang / 4.6)), a = lang / n, b = .5, H = min(vA.w - 1.6, 7.5);
            vec2 p = vec2(u - (floor(u / a) + .5) * a, h);
            float da = step(3.2, lang) * step(5.2, vA.w) * step(vB.x, 1.8);
            float d = p.y > H - b ? length(p - vec2(0., H - b)) - b : max(abs(p.x) - b, 2.4 - p.y);
            float w = max(px.x, px.y);
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.66, .62, .54), da * smoothstep(.16 + w, .16, d));
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.07, .085, .11), da * smoothstep(w, 0., d));
          } else if (vB.y > .5 && lang > 2.4) {
            float weite = vB.y > 1.5 ? 4.2 : 2.7 + zufall * .7;
            float anzahl = max(1., floor((lang - .8) / weite));
            float abstand = lang / anzahl;
            float spalte = floor(u / abstand), etage = floor(h / stock);
            vec2 p = vec2(u - (spalte + .5) * abstand, h - etage * stock - 1.55);
            // je Fenster leicht unterschiedlich; im Erdgeschoss einzelne Terrassentüren
            float w = fract(sin(spalte * 12.99 + etage * 78.23 + zufall * 311.7 + floor(lang * 10.)) * 43758.5);
            vec2 halb = vB.y > 1.5 ? vec2(1.5, .5) : vec2(w > .7 ? .85 : .55, .66);
            if (vB.y < 1.5 && etage < .5 && w > .8) { halb.y = 1.05; p.y += .4; }
            float oben = etage * stock + 1.55 + .85, unten = etage * stock + .75;
            float platz = step(oben, vA.w) * step(vB.x, unten) * step(-.5, etage) * step(w, .92);
            float rahmen = feld(p, halb + .09, px * .7) * platz, glas = feld(p, halb, px * .7) * platz;
            glas *= 1. - smoothstep(.035 + px.x, .035, abs(p.x)) * step(px.x, .12);
            vec3 scheibe = mix(vec3(.05, .07, .09), vec3(.24, .31, .37), clamp(p.y / halb.y * .5 + .5, 0., 1.) * (.4 + .6 * w));
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.86, .85, .82), rahmen);
            diffuseColor.rgb = mix(diffuseColor.rgb, scheibe, glas);
          }
        }`);
    };
    const m = new THREE.Mesh(g, mat);
    m.castShadow = m.receiveShadow = true;
    daecher.add(m);
  }

  daecher.add(machTuerme(K.tuerme ?? []));
  const baeume = machBaeume(baum, K, B, H, handy);
  szene.add(baeume);
  const details = machDetails(await hole('details.json.gz', 'json'), hoehe, handy);
  szene.add(details.autos, details.zaeune, details.moebel);

  // --- Grundstücke (erst bei Bedarf geladen) ---
  let grund = null, grundLinien = null, auswahl = null;
  const linie = (ringe, farbe, hub) => {
    const p = [];
    for (const ring of ringe) for (let i = 0; i + 1 < ring.length; i++) {
      const [x1, y1] = ring[i], [x2, y2] = ring[i + 1];
      const t = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 4));
      for (let k = 0; k < t; k++) for (const q of [k / t, (k + 1) / t]) {
        const x = x1 + (x2 - x1) * q, y = y1 + (y2 - y1) * q;
        p.push(x, hoehe(x, y) + hub, -y);
      }
    }
    const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
    return new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: farbe }));
  };
  const zeigeGrund = async an => {
    if (an && !grund) {
      grund = await hole('grundstuecke.json.gz', 'json');
      grundLinien = linie(grund.flatMap(g => g[3]), 0xffffff, .5);
      szene.add(grundLinien);
    }
    if (grundLinien) grundLinien.visible = $('e-kataster').checked;
    if (!an && auswahl) { waehle(null); orte.zeige(null); }
    neu();
  };
  const imRing = (ring, x, y) => {
    let d = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [a, b] = ring[i], [c, e] = ring[j];
      if (b > y !== e > y && x < (c - a) * (y - b) / (e - b) + a) d = !d;
    }
    return d;
  };
  function waehle(g) {
    if (auswahl) { szene.remove(auswahl); auswahl.geometry.dispose(); auswahl.material.dispose(); auswahl = null; }
    if (g) {
      auswahl = linie(g[3], 0xffc400, .9);
      szene.add(auswahl);
      orte.zeige({ n: `Grundstück ${g[1]}`, a: `KG ${g[0]}`, i: [['Fläche', `ca. ${g[2].toLocaleString('de-AT')} m²`]], u: '' });
    }
    neu();
  }
  const strahl = new THREE.Raycaster();
  let druck = null;
  renderer.domElement.addEventListener('pointerdown', e => { flug = null; $('treffer').hidden = true; document.activeElement?.blur(); druck = e.isPrimary ? [e.clientX, e.clientY] : null; });
  renderer.domElement.addEventListener('pointerup', e => {
    if (!druck || Math.hypot(e.clientX - druck[0], e.clientY - druck[1]) > 6) return;
    strahl.setFromCamera(new THREE.Vector2(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2), kamera);
    const t = strahl.intersectObjects(gelaende.children)[0];
    if (!t) return;
    const x = t.point.x, y = -t.point.z, route = orte.routeBei(x, y);
    if (route) { waehle(null); return orte.zeige(route); }
    if (!grund || !$('e-kataster').checked) { if (orte.offen) orte.zeige(null); return; }
    waehle(grund.find(g => imRing(g[3][0], x, y) && !g[3].slice(1).some(r => imRing(r, x, y))) || null);
  });

  // --- Kamera, Sonne, Bildwechsel ---
  const [mx, my] = K.mitte, ziel = new THREE.Vector3(mx, hoehe(mx, my), -my);
  const steuer = new MapControls(kamera, renderer.domElement);
  steuer.target.copy(ziel);
  kamera.position.set(ziel.x - 420, ziel.y + 330, ziel.z + 460); // Blick vom Rheintal Richtung Hang
  Object.assign(steuer, { enableDamping: true, dampingFactor: .08, minDistance: 25, maxDistance: 5000, maxPolarAngle: 1.5 });

  const stelleSonne = () => {
    const uhr = +$('zeit').value;
    $('uhr').textContent = `${Math.floor(uhr)}:${String(uhr % 1 * 60).padStart(2, '0')} Uhr (21. Juni)`;
    // Sommerzeit -> Ortszeit bei 9,66° Ost: rund 1 h 23 min früher
    const w = (uhr - 13.39) * Math.PI / 12, br = 47.29 * Math.PI / 180, de = 23.44 * Math.PI / 180;
    const hoch = Math.sin(br) * Math.sin(de) + Math.cos(br) * Math.cos(de) * Math.cos(w);
    const ost = -Math.cos(de) * Math.sin(w), nord = Math.cos(br) * Math.sin(de) - Math.sin(br) * Math.cos(de) * Math.cos(w);
    sonne.userData.r = new THREE.Vector3(ost, hoch, -nord);
    sonne.intensity = 2.6 * Math.min(1, .35 + hoch);
    neu();
  };
  const nahZahl = handy ? 4 : 9;
  const bilder = () => {
    const d = k => Math.max(Math.abs(k.x - steuer.target.x), Math.abs(k.z - steuer.target.z));
    const weit = kamera.position.distanceTo(steuer.target) > 2200;
    const soll = new Set(weit ? [] : [...kacheln].sort((a, b) => d(a) - d(b)).slice(0, nahZahl));
    for (const k of kacheln) {
      if (soll.has(k) && !k.nah && !k.laedt) {
        k.laedt = true;
        ladeBild(`nah_${k.r}_${k.s}.jpg`).then(t => { k.nah = k.mat.map = t; neu(); }, console.warn).finally(() => { k.laedt = false; });
      } else if (!soll.has(k) && k.nah) {
        k.mat.map = k.fern; k.nah.dispose(); k.nah = null;
      }
    }
  };

  const feinDa = new Set((F?.kacheln ?? []).map(k => k.join())), feinLaedt = new Set();
  const feinBild = () => {
    if (!F) return;
    const c = kamera.position, t = steuer.target, dist = c.distanceTo(t);
    if (dist > 900) return;
    const q = Math.min(1, 110 / Math.max(1, Math.hypot(t.x - c.x, t.z - c.z))) * .5 + (dist < 260 ? .5 : 0);
    const fx = (c.x + (t.x - c.x) * Math.min(1, q)) / F.kachel, fy = (c.z + (t.z - c.z) * Math.min(1, q) + H) / F.kachel;
    const s0 = Math.round(fx - FN / 2), r0 = Math.round(fy - FN / 2);
    for (let r = r0; r < r0 + FN; r++) for (let s = s0; s < s0 + FN; s++) {
      const id = r + ',' + s;
      if (!feinDa.has(id) || feinLaedt.has(id)) continue;
      const platz = (r % FN) * FN + s % FN, p = fein.uFeinPlatz.value[platz];
      if (p.x === s && p.y === r) continue;
      feinLaedt.add(id);
      hole(`fein_${r}_${s}.jpg`, 'blob').then(b => createImageBitmap(b)).then(bild => {
        const q = new THREE.Texture(bild);
        Object.assign(q, { colorSpace: THREE.SRGBColorSpace, generateMipmaps: false, minFilter: THREE.LinearFilter, flipY: false });
        q.needsUpdate = true;
        renderer.copyTextureToTexture(q, fein.uFein.value, null, new THREE.Vector2(s % FN * F.px, r % FN * F.px));
        p.set(s, r);
        q.dispose(); bild.close(); neu();
      }, console.warn).finally(() => feinLaedt.delete(id));
    }
  };

  // Sanfter Flug zu einem Ort
  let flug = null;
  const flieg = (x, y, dist) => {
    const von = steuer.target.clone(), nach = new THREE.Vector3(x, hoehe(x, y), -y), a = kamera.position.clone().sub(von);
    const r = a.clone().setY(0).normalize().multiplyScalar(dist * .8).setY(dist * .55);
    const dauer = matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : 1400;
    flug = { t0: performance.now(), dauer, von, nach, a, r, hub: Math.min(500, von.distanceTo(nach) * .25) };
    neu();
  };
  const orte = machOrte(await hole('orte.json.gz', 'json'), { hoehe, kamera, handy, flieg, neu, holeAdressen: () => hole('adressen.json.gz', 'json') });
  szene.add(orte.gruppe);
  for (const e of document.querySelectorAll('[data-orte]')) {
    const setze = () => e.dataset.orte.split(' ').forEach(k => orte.schalte(k, e.checked));
    e.addEventListener('change', setze); setze();
  }

  function neu() { offen = true; }
  const groesse = () => {
    renderer.setSize(innerWidth, innerHeight, false);
    kamera.aspect = innerWidth / innerHeight; kamera.updateProjectionMatrix(); neu();
  };
  addEventListener('resize', groesse);
  steuer.addEventListener('change', neu);
  $('zeit').addEventListener('input', stelleSonne);
  for (const r of document.getElementsByName('modus')) r.addEventListener('change', () => { stil.uModus.value = +r.value; neu(); });
  $('e-linien').addEventListener('change', e => { stil.uLinien.value = +e.target.checked; neu(); });
  $('e-haus').addEventListener('change', e => { daecher.visible = e.target.checked; neu(); });
  $('e-fenster').addEventListener('change', e => { fenster.uFenster.value = +e.target.checked; neu(); });
  $('e-baum').addEventListener('change', e => { baeume.visible = e.target.checked; neu(); });
  for (const e of ['autos', 'zaeune', 'moebel']) $('e-' + e).addEventListener('change', a => { details[e].visible = a.target.checked; neu(); });
  $('e-kataster').addEventListener('change', e => zeigeGrund(e.target.checked).catch(console.error));

  const zeichne = () => {
    const t = steuer.target;
    t.x = Math.min(B, Math.max(0, t.x)); t.z = Math.min(0, Math.max(-H, t.z));
    const dy = hoehe(t.x, -t.z) - t.y;  // Drehpunkt bleibt auf dem Gelände
    t.y += dy; kamera.position.y += dy;
    const p = kamera.position;
    p.y = Math.max(p.y, hoehe(p.x, -p.z) + 4);
    sonne.target.position.copy(t);
    sonne.position.copy(t).addScaledVector(sonne.userData.r, 2000);
    bilder();
    feinBild();
    if (baeume.visible) baeume.userData.fokus(kamera, t);
    details.blick(kamera);
    renderer.render(szene, kamera);
    orte.zeichne(innerWidth, innerHeight);
  };
  const schleife = () => {
    requestAnimationFrame(schleife);
    if (flug) {
      const q = Math.min(1, (performance.now() - flug.t0) / flug.dauer), s = q * q * (3 - 2 * q);
      steuer.target.lerpVectors(flug.von, flug.nach, s);
      kamera.position.lerpVectors(flug.a, flug.r, s).add(steuer.target);
      kamera.position.y += Math.sin(q * Math.PI) * flug.hub;
      if (q === 1) flug = null;
      offen = true;
    }
    steuer.update();
    if (offen) { offen = false; zeichne(); }
  };
  stelleSonne();
  groesse();
  status.hidden = true;
  schleife();
  window.karte = { kamera, steuer, neu, renderer };
}
