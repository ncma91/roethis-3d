import * as THREE from 'three';
import { MapControls } from './lib/MapControls.js';
import { machBaeume } from './baeume.js?v=lokal';
import { machDetails } from './details.js?v=lokal';
import { machTuerme } from './tuerme.js?v=lokal';
import { machOrte } from './orte.js?v=lokal';
import { machHimmel, machGras, rauschbild } from './nah.js?v=lokal';
import { machStandort } from './standort.js?v=lokal';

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
  let offen = true, himmelStellen = null;
  const K = await hole('karte.json', 'json');
  const [gel, dach, wand, baum] = await Promise.all(
    ['gelaende.bin.gz', 'daecher.bin.gz', 'waende.bin.gz', 'baeume.bin.gz'].map(n => hole(n, 'arrayBuffer')));
  document.title = `${K.ort} in 3D`;
  $('quelle').textContent = K.namensnennung;

  const B = K.bbox[2] - K.bbox[0], H = K.bbox[3] - K.bbox[1];
  const nx = B / K.schritt + 1, ny = H / K.schritt + 1;
  const roh = new Uint16Array(gel); // je Zeile als Differenzen gespeichert
  for (let j = 0, k = 0; j < ny; j++) { let z = 0; for (let i = 0; i < nx; i++, k++) roh[k] = z = (z + roh[k]) & 65535; }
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
  szene.add(machHimmel(stelle => { himmelStellen = stelle; }));
  szene.fog = new THREE.Fog(0xbcd0e0, 2500, 9000);
  const kamera = new THREE.PerspectiveCamera(50, 1, 2, 16000);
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
  const rau = rauschbild(renderer);
  const machMaterial = karte => {
    const m = new THREE.MeshLambertMaterial({ map: karte, side: THREE.DoubleSide, shadowSide: THREE.DoubleSide });
    m.onBeforeCompile = s => {
      Object.assign(s.uniforms, stil, F ? fein : {}, { uRau: { value: rau } });
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying float vH; varying vec2 vSued; attribute vec3 ziegel; varying vec3 vZiegel;')
        .replace('#include <begin_vertex>', `#include <begin_vertex>\nvH = position.y; vSued = vec2(position.x, position.z + ${H.toFixed(1)}); vZiegel = ziegel;`);
      s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
        varying float vH; varying vec2 vSued; varying vec3 vZiegel; uniform sampler2D uRau; ${F ? `uniform sampler2D uFein; uniform vec2 uFeinPlatz[16];` : ''}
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
        { // Feinstruktur aus der Nähe: Halme, Belagskorn, Dachziegel. Die Farbe bleibt die des Luftbilds.
          float weg = length(vViewPosition), nah = 1. - smoothstep(60., 260., weg);
          if (nah > 0. && uModus < .5) {
            vec3 f = diffuseColor.rgb;
            vec4 r1 = texture2D(uRau, vSued / 1.7), r2 = texture2D(uRau, vSued.yx / 9.3);
            float gruen = smoothstep(.0, .035, f.g * 2. - f.r - f.b) * step(vZiegel.z, .5);
            vec4 r3 = texture2D(uRau, vSued.yx / .83 + .37);
            float korn = mix((r1.r - .5) * .40 + (r2.r - .5) * .22, (r1.g - .5) * .9 + (r3.g - .5) * 1.1 * (1. - smoothstep(15., 60., weg)) + (r2.b - .5) * .6, gruen);
            if (vZiegel.z > .5 && vZiegel.z < 1.5) {
              vec2 z = vZiegel.xy / vec2(.24, .34), b = fwidth(z);
              float reihe = floor(z.y), scharf = 1. - smoothstep(.25, .8, max(b.x, b.y));
              float fug = fract(z.y), lang = fract(z.x + .5 * mod(reihe, 2.));
              float solar = smoothstep(.012, .05, f.b - f.r) * step(dot(f, vec3(.333)), .12);
              float eigen = texture2D(uRau, vec2(floor(z.x + .5 * mod(reihe, 2.)), reihe) / 256.).r - .5;
              korn = (1. - solar) * scharf * (.16 - .52 * smoothstep(.82, 1., fug) - .20 * pow(abs(lang * 2. - 1.), 6.) + eigen * .30) + korn * .35;
            }
            diffuseColor.rgb = f * clamp(1. + korn * nah, .3, 1.8);
          }
        }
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
  // Geländenetz je Kachel: grob (4 m) überall, fein (2 m) um den Blickpunkt
  const GROB = 4 / K.schritt, ganz = K.kachel / K.schritt, netzIndex = {};
  const machNetz = (r, s, weite) => {
    const N = ganz / weite;
    if (!netzIndex[N]) {
      const index = new Uint32Array(N * N * 6);
      for (let j = 0, k = 0; j < N; j++) for (let i = 0; i < N; i++) {
        const a = j * (N + 1) + i, c = a + N + 1;
        index.set([a, c, a + 1, a + 1, c, c + 1], k); k += 6;
      }
      netzIndex[N] = new THREE.BufferAttribute(index, 1);
    }
    const pos = new Float32Array((N + 1) ** 2 * 3), nor = new Float32Array(pos.length), uv = new Float32Array((N + 1) ** 2 * 2);
    const m = K.schritt * weite;
    for (let j = 0, p = 0; j <= N; j++) for (let i = 0; i <= N; i++, p++) {
      const gi = (s * N + i) * weite, gj = (r * N + j) * weite;
      let z = hoeheIJ(gi, gj);
      // Rand des feinen Netzes an das grobe Nachbarnetz angleichen, damit keine Spalten entstehen
      if (weite < GROB) {
        if ((i === 0 || i === N) && j % GROB) z = (hoeheIJ(gi, gj - 1) + hoeheIJ(gi, gj + 1)) / 2;
        else if ((j === 0 || j === N) && i % GROB) z = (hoeheIJ(gi - 1, gj) + hoeheIJ(gi + 1, gj)) / 2;
      }
      const dx = hoeheIJ(gi - weite, gj) - hoeheIJ(gi + weite, gj), dz = hoeheIJ(gi, gj - weite) - hoeheIJ(gi, gj + weite), l = Math.hypot(dx, 2 * m, dz);
      pos[p * 3] = gi * K.schritt; pos[p * 3 + 1] = z; pos[p * 3 + 2] = gj * K.schritt - H;
      nor[p * 3] = dx / l; nor[p * 3 + 1] = 2 * m / l; nor[p * 3 + 2] = dz / l;
      uv[p * 2] = i / N; uv[p * 2 + 1] = 1 - j / N;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    g.setIndex(netzIndex[N]);
    return g;
  };
  for (let r = 0; r < K.zeilen; r++) for (let s = 0; s < K.spalten; s++) {
    const g = machNetz(r, s, GROB);
    const fern = await ladeBild(`fern_${r}_${s}.jpg`);
    const mat = machMaterial(fern);
    const netz = new THREE.Mesh(g, mat);
    netz.receiveShadow = true;
    gelaende.add(netz);
    kacheln.push({ r, s, mat, fern, netz, grob: g, nah: null, laedt: false, x: (s + .5) * K.kachel, z: (r + .5) * K.kachel - H });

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
      // Koordinaten entlang Traufe und Gefälle, dazu Art (1 geneigt, 2 flach)
      const zi = new Float32Array(np * 3), dn = dg.attributes.normal.array;
      for (let i = 0; i < np; i++) {
        const [a, c, e] = dn.subarray(i * 3, i * 3 + 3), w = Math.hypot(a, e);
        if (w < .12) { zi[i * 3 + 2] = 2; continue; }
        const x = dp[i * 3], z = dp[i * 3 + 2];
        zi[i * 3] = (x * -e + z * a) / w; zi[i * 3 + 1] = (x * a + z * e) / w / Math.max(.2, Math.abs(c)); zi[i * 3 + 2] = 1;
      }
      dg.setAttribute('ziegel', new THREE.BufferAttribute(zi, 3));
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
        float hash2(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
        float weich2(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
          return mix(mix(hash2(i), hash2(i + vec2(1, 0)), f.x), mix(hash2(i + vec2(0, 1)), hash2(i + vec2(1, 1)), f.x), f.y); }
        float feld(vec2 p, vec2 halb, vec2 weich) {
          vec2 d = smoothstep(halb + weich, halb - weich, abs(p));
          return d.x * d.y;
        }`).replace('#include <color_fragment>', `#include <color_fragment>
        if (uFenster > .5 && vB.y > -.5) {
          float zufall = floor(vB.w * 997.) / 997.;
          float h = vA.z, u = vA.x, lang = vA.y;
          vec2 px = vec2(fwidth(u), fwidth(h));
          float stock = vB.y > 1.5 ? 3.6 : 2.75;
          // Putzstruktur und leichte Verwitterung
          float fern_ = length(vViewPosition);
          float putzkorn = hash2(floor(vec2(u, h) * 38.)) - .5, wolke = weich2(vec2(u * .7 + zufall * 90., h * .5)) - .5;
          diffuseColor.rgb *= 1. + putzkorn * .10 * (1. - smoothstep(12., 45., fern_)) + wolke * .09;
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
            if (vB.y < 1.5) {
              // Fensterläden bei einem Teil der Häuser, Fensterbank und Schatten darunter
              float laden = step(.62, fract(zufall * 7.31)) * step(halb.x, .6) * platz;
              float l = feld(vec2(abs(p.x) - halb.x - .36, p.y), vec2(.25, halb.y + .04), px * .7) * laden;
              vec3 lf = zufall < .4 ? vec3(.05, .13, .08) : zufall < .7 ? vec3(.17, .09, .05) : vec3(.20, .22, .23);
              float lamelle = 1. - .35 * step(.6, fract(p.y / .09)) * step(px.y, .04);
              diffuseColor.rgb = mix(diffuseColor.rgb, lf * lamelle, l);
              float bank = feld(p + vec2(0., halb.y + .13), vec2(halb.x + .13, .035), px * .7) * platz * step(halb.y, 1.);
              float schatten = feld(p + vec2(0., halb.y + .22), vec2(halb.x + .13, .06), px * .7) * platz * step(halb.y, 1.);
              diffuseColor.rgb *= 1. - .35 * schatten;
              diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.55, .54, .51), bank);
              // Haustür in einem der freien Felder des Erdgeschosses
              float tuer = step(.92, w) * step(etage, .5) * step(-.5, etage) * step(2.5, vA.w) * step(vB.x, .5);
              vec2 q = vec2(p.x, h - 1.06);
              float zarge = feld(q, vec2(.60, 1.12), px * .7) * tuer, blatt = feld(q, vec2(.5, 1.03), px * .7) * tuer;
              diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.72, .70, .66), zarge);
              diffuseColor.rgb = mix(diffuseColor.rgb, mix(lf * 1.3, vec3(.10, .12, .14), feld(q - vec2(.18, .25), vec2(.09, .55), px)), blatt);
            }
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.86, .85, .82), rahmen);
            float laibung = smoothstep(halb.y - .16, halb.y, p.y) + smoothstep(halb.x - .10, halb.x, p.x) * .6;
            diffuseColor.rgb = mix(diffuseColor.rgb, scheibe * (1. - .5 * clamp(laibung, 0., 1.)), glas);
          }
        }`);
    };
    const m = new THREE.Mesh(g, mat);
    m.castShadow = m.receiveShadow = true;
    daecher.add(m);
    // Bodenstreifen unter dem Dachvorsprung
    const sa = new Uint8Array(await hole('saum.bin.gz', 'arrayBuffer')), sp = [], sf = [], q = new THREE.Color();
    for (let i = 0; i < n; i++) {
      if (w[i * 14 + 11] !== 0) continue;
      const [x1, y1, x2, y2] = w.subarray(i * 14, i * 14 + 4), k = (w[i * 14 + 12] - 1) * 4, d = sa[k] / 50, L = Math.hypot(x2 - x1, y2 - y1);
      if (!(d > .15) || L < .3) continue;
      const tx = (x2 - x1) / L, ty = (y2 - y1) / L, t = Math.max(1, Math.round((L + 2 * d) / 3));
      q.setRGB(sa[k + 1] / 255, sa[k + 2] / 255, sa[k + 3] / 255, THREE.SRGBColorSpace);
      const pt = (a, b) => { const x = x1 + tx * a + ty * b, y = y1 + ty * a - tx * b; sp.push(x, hoehe(x, y) + .05, -y); sf.push(q.r, q.g, q.b); };
      for (let j = 0; j < t; j++) {
        const a = -d + (L + 2 * d) * j / t, b = -d + (L + 2 * d) * (j + 1) / t;
        pt(a, -.05); pt(a, d); pt(b, d); pt(a, -.05); pt(b, d); pt(b, -.05);
      }
    }
    const sg = new THREE.BufferGeometry();
    sg.setAttribute('position', new THREE.Float32BufferAttribute(sp, 3));
    sg.setAttribute('color', new THREE.Float32BufferAttribute(sf, 3));
    sg.setAttribute('normal', new THREE.Float32BufferAttribute(new Float32Array(sp.length).map((_, i) => i % 3 === 1 ? 1 : 0), 3));
    const sm = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 });
    sm.onBeforeCompile = s => {
      s.uniforms.uRau = { value: rau };
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vOrt;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvOrt = position.xz;');
      s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec2 vOrt; uniform sampler2D uRau;')
        .replace('#include <normal_fragment_begin>', '#include <normal_fragment_begin>\nnormal = normalize(vNormal);')
        .replace('#include <color_fragment>', '#include <color_fragment>\ndiffuseColor.rgb *= .62 + .76 * texture2D(uRau, vOrt / 1.3).r;');
    };
    const streifen = new THREE.Mesh(sg, sm);
    streifen.receiveShadow = true;
    daecher.add(streifen);
  }

  daecher.add(machTuerme(K.tuerme ?? []));
  const baeume = machBaeume(baum, K, B, H, handy);
  szene.add(baeume);
  const gras = machGras(new Uint8Array(await hole('bewuchs.bin.gz', 'arrayBuffer')), { B, H, hoehe, handy, bild: (r, s) => kacheln[r * K.spalten + s]?.fern.image, kachel: K.kachel });
  szene.add(gras);
  const details = machDetails(await hole('details.json.gz', 'json'), hoehe, handy);
  if (details.kamine) daecher.add(details.kamine);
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
  Object.assign(steuer, { enableDamping: true, dampingFactor: .08, minDistance: 6, maxDistance: 5000, maxPolarAngle: 1.55 });

  const stelleSonne = () => {
    const uhr = +$('zeit').value;
    $('uhr').textContent = `${Math.floor(uhr)}:${String(uhr % 1 * 60).padStart(2, '0')} Uhr (21. Juni)`;
    // Sommerzeit -> Ortszeit bei 9,66° Ost: rund 1 h 23 min früher
    const w = (uhr - 13.39) * Math.PI / 12, br = 47.29 * Math.PI / 180, de = 23.44 * Math.PI / 180;
    const hoch = Math.sin(br) * Math.sin(de) + Math.cos(br) * Math.cos(de) * Math.cos(w);
    const ost = -Math.cos(de) * Math.sin(w), nord = Math.cos(br) * Math.sin(de) - Math.sin(br) * Math.cos(de) * Math.cos(w);
    sonne.userData.r = new THREE.Vector3(ost, hoch, -nord);
    sonne.intensity = 2.6 * Math.min(1, .35 + hoch);
    himmelStellen?.(sonne.userData.r);
    neu();
  };
  const nahZahl = handy ? 4 : 9;
  const bilder = () => {
    const d = k => Math.max(Math.abs(k.x - steuer.target.x), Math.abs(k.z - steuer.target.z));
    const weit = kamera.position.distanceTo(steuer.target) > 2200;
    const soll = new Set(weit ? [] : [...kacheln].sort((a, b) => d(a) - d(b)).slice(0, nahZahl));
    for (const k of kacheln) {
      const g = soll.has(k) && kamera.position.distanceTo(steuer.target) < 1300;
      if (g !== (k.netz.geometry !== k.grob)) {
        if (!g) k.netz.geometry.dispose();
        k.netz.geometry = g ? machNetz(k.r, k.s, 1) : k.grob;
      }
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
  let standort = null;
  const orte = machOrte(await hole('orte.json.gz', 'json'), { hoehe, kamera, handy, neu, flieg: (...a) => { standort?.loslassen(); flieg(...a); }, holeAdressen: () => hole('adressen.json.gz', 'json') });
  szene.add(orte.gruppe);
  for (const e of document.querySelectorAll('[data-orte]')) {
    const setze = () => e.dataset.orte.split(' ').forEach(k => orte.schalte(k, e.checked));
    e.addEventListener('change', setze); setze();
  }

  if (K.grad) {
    standort = machStandort({ K, B, H, hoehe, kamera, steuer, flieg, neu, knopf: $('standort'), meldung: $('meldung') });
    szene.add(standort.gruppe);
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
  $('e-baum').addEventListener('change', e => { baeume.visible = gras.visible = e.target.checked; neu(); });
  for (const e of ['autos', 'zaeune', 'moebel']) $('e-' + e).addEventListener('change', a => { details[e].visible = a.target.checked; neu(); });
  $('e-kataster').addEventListener('change', e => zeigeGrund(e.target.checked).catch(console.error));

  const zeichne = () => {
    const t = steuer.target;
    t.x = Math.min(B, Math.max(0, t.x)); t.z = Math.min(0, Math.max(-H, t.z));
    const dy = hoehe(t.x, -t.z) - t.y;  // Drehpunkt bleibt auf dem Gelände
    t.y += dy; kamera.position.y += dy;
    const p = kamera.position;
    p.y = Math.max(p.y, hoehe(p.x, -p.z) + 1.7);
    const naehe = THREE.MathUtils.clamp(p.distanceTo(t) * .025, .2, 2);
    if (Math.abs(kamera.near / naehe - 1) > .15) { kamera.near = naehe; kamera.updateProjectionMatrix(); }
    if (gras.visible) gras.userData.blick(kamera);
    sonne.target.position.copy(t);
    sonne.position.copy(t).addScaledVector(sonne.userData.r, 2000);
    // Schattenbereich folgt dem Blick: nah scharf, fern weit
    const e = [40, 80, 160, 300, 450].find(v => v > p.distanceTo(t) * 1.3) ?? 450, sk = sonne.shadow.camera;
    if (sk.right !== e) {
      Object.assign(sk, { left: -e, right: e, top: e, bottom: -e }); sk.updateProjectionMatrix();
      sonne.shadow.normalBias = 1.2 * Math.max(.12, e / 450); sonne.shadow.bias = -.0006 * Math.max(.3, e / 450);
    }
    bilder();
    feinBild();
    if (baeume.visible) baeume.userData.fokus(kamera, t);
    details.blick(kamera);
    standort?.zeichne();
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
    standort?.schritt(!!flug);
    steuer.update();
    if (offen) { offen = false; zeichne(); }
  };
  stelleSonne();
  groesse();
  status.hidden = true;
  schleife();
  window.karte = { kamera, steuer, neu, renderer };
}
