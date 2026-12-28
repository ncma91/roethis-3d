import * as THREE from 'three';
import { MapControls } from './lib/MapControls.js';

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
  const machMaterial = karte => {
    const m = new THREE.MeshLambertMaterial({ map: karte });
    m.onBeforeCompile = s => {
      Object.assign(s.uniforms, stil);
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying float vH;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvH = position.y;');
      s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
        varying float vH; uniform float uModus, uLinien, uMin, uMax;
        vec3 rampe(float t) {
          vec3 a = vec3(.16,.40,.22), b = vec3(.62,.70,.34), c = vec3(.80,.62,.34), d = vec3(.93,.91,.86);
          return t < .33 ? mix(a, b, t / .33) : t < .66 ? mix(b, c, (t - .33) / .33) : mix(c, d, (t - .66) / .34);
        }`).replace('#include <map_fragment>', `#include <map_fragment>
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
      const [ab, np, nt] = e;
      const q = new Float32Array(dach, ab, np * 3), dp = new Float32Array(np * 3), du = new Float32Array(np * 2);
      for (let i = 0; i < np; i++) {
        const x = q[i * 3], y = q[i * 3 + 1];
        dp.set([x, q[i * 3 + 2], -y], i * 3);
        du.set([x / K.kachel - s, 1 - ((H - y) / K.kachel - r)], i * 2);
      }
      const dg = new THREE.BufferGeometry();
      dg.setAttribute('position', new THREE.BufferAttribute(dp, 3));
      dg.setAttribute('uv', new THREE.BufferAttribute(du, 2));
      dg.setIndex(new THREE.BufferAttribute(new Uint32Array(dach, ab + np * 12, nt * 3), 1));
      dg.computeVertexNormals();
      const dm = new THREE.Mesh(dg, mat);
      dm.castShadow = dm.receiveShadow = true;
      daecher.add(dm);
    }
    status.textContent = `Karte wird geladen … ${Math.round(kacheln.length / (K.zeilen * K.spalten) * 100)} %`;
  }

  // --- Wände ---
  {
    const w = new Float32Array(wand), n = w.length / 8;
    const p = new Float32Array(n * 18), f = new Float32Array(n * 18), c = new THREE.Color();
    for (let i = 0; i < n; i++) {
      const [x1, y1, x2, y2, z1, z2, z0, id] = w.subarray(i * 8, i * 8 + 8);
      p.set([x1, z0, -y1, x2, z0, -y2, x2, z2, -y2, x1, z0, -y1, x2, z2, -y2, x1, z1, -y1], i * 18);
      const zufall = Math.abs(Math.sin(id * 78.233) * 43758.5) % 1;
      c.setHSL(.09 + zufall * .04, .12 + zufall * .15, .8 + (zufall * 7 % 1) * .1);
      for (let k = 0; k < 6; k++) f.set([c.r, c.g, c.b], i * 18 + k * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(p, 3));
    g.setAttribute('color', new THREE.BufferAttribute(f, 3));
    g.computeVertexNormals();
    const m = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
    m.castShadow = m.receiveShadow = true;
    daecher.add(m);
  }

  // --- Bäume ---
  const baeume = new THREE.Group();
  szene.add(baeume);
  {
    // Je Kachel eigene Instanzgruppe, damit nicht sichtbare Kacheln entfallen.
    const b = new Float32Array(baum), eimer = new Map();
    for (let i = 0; i < b.length; i += 8) {
      const nadel = b[i + 3] > 17, schl = `${b[i] / K.kachel | 0}_${b[i + 1] / K.kachel | 0}_${nadel}`;
      if (!eimer.has(schl)) eimer.set(schl, []);
      eimer.get(schl).push(i);
    }
    const kugel = new THREE.IcosahedronGeometry(1, handy ? 0 : 1), kegel = new THREE.ConeGeometry(1, 1, 7);
    const mat = new THREE.MeshLambertMaterial(), m4 = new THREE.Matrix4(), c = new THREE.Color();
    for (const [schl, liste] of eimer) {
      const nadel = schl.endsWith('true');
      const im = new THREE.InstancedMesh(nadel ? kegel : kugel, mat, liste.length);
      liste.forEach((i, k) => {
        const [x, y, z, h, r, R, G, Bl] = b.subarray(i, i + 8);
        if (nadel) m4.makeScale(r * 1.15, h, r * 1.15).setPosition(x, z + h / 2, -y);
        else m4.makeScale(r * 1.8, h * .45, r * 1.8).setPosition(x, z + h * .54, -y);
        im.setMatrixAt(k, m4);
        im.setColorAt(k, c.setRGB(R * 1.15, G * 1.2, Bl * 1.05, THREE.SRGBColorSpace));
      });
      im.castShadow = true;
      im.computeBoundingSphere();
      baeume.add(im);
    }
  }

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
    if (!an) waehle(null);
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
    $('info').hidden = !g;
    if (g) {
      auswahl = linie(g[3], 0xffc400, .9);
      szene.add(auswahl);
      const titel = document.createElement('strong');
      titel.textContent = `Grundstück ${g[1]}`;
      $('info').replaceChildren(titel, `KG ${g[0]} · ca. ${g[2].toLocaleString('de-AT')} m²`);
    }
    neu();
  }
  const strahl = new THREE.Raycaster();
  let druck = null;
  renderer.domElement.addEventListener('pointerdown', e => { druck = e.isPrimary ? [e.clientX, e.clientY] : null; });
  renderer.domElement.addEventListener('pointerup', e => {
    if (!druck || !grund || !$('e-kataster').checked || Math.hypot(e.clientX - druck[0], e.clientY - druck[1]) > 6) return;
    strahl.setFromCamera(new THREE.Vector2(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2), kamera);
    const t = strahl.intersectObjects(gelaende.children)[0];
    if (!t) return waehle(null);
    const x = t.point.x, y = -t.point.z;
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

  let offen = true;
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
  $('e-baum').addEventListener('change', e => { baeume.visible = e.target.checked; neu(); });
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
    renderer.render(szene, kamera);
  };
  const schleife = () => {
    requestAnimationFrame(schleife);
    steuer.update();
    if (offen) { offen = false; zeichne(); }
  };
  stelleSonne();
  groesse();
  status.hidden = true;
  schleife();
  window.karte = { kamera, steuer, neu, renderer };
}
