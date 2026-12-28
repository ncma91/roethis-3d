// Bäume in zwei Stufen: überall einfache Kronen, rund um den Blickpunkt detaillierte mit Stamm und Blattwerk.
import * as THREE from 'three';

const RAUSCHEN = `
  float hash3(vec3 p) { p = fract(p * vec3(.1031, .1030, .0973)); p += dot(p, p.yzx + 33.33); return fract((p.x + p.y) * p.z); }
  float rausch(vec3 p) {
    vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
    return mix(mix(mix(hash3(i), hash3(i + vec3(1,0,0)), f.x), mix(hash3(i + vec3(0,1,0)), hash3(i + vec3(1,1,0)), f.x), f.y),
               mix(mix(hash3(i + vec3(0,0,1)), hash3(i + vec3(1,0,1)), f.x), mix(hash3(i + vec3(0,1,1)), hash3(i + vec3(1,1,1)), f.x), f.y), f.z);
  }`;

// Alle Formen: Höhe 0..1, Kronenradius 1. Farbkanal rot = Helligkeit, grün = 1 bei Rinde.
function netz(dreiecke) {
  const pos = [], idx = [], hell = [], punkte = new Map();
  for (const [ecken, rinde] of dreiecke) for (const e of ecken) {
    const k = e.map(v => v.toFixed(4)).join() + rinde;
    if (!punkte.has(k)) { punkte.set(k, pos.length / 3); pos.push(...e); hell.push(rinde ? 1 : .55 + .5 * e[1], rinde, 0); }
    idx.push(punkte.get(k));
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('merkmal', new THREE.Float32BufferAttribute(hell, 3));
  g.setAttribute('blattuv', new THREE.Float32BufferAttribute(new Float32Array(pos.length / 3 * 2), 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

function stamm(dick, bis) {
  const t = [], n = 5, p = (i, y, r) => [Math.cos(i / n * 6.2832) * r, y, Math.sin(i / n * 6.2832) * r];
  for (let i = 0; i < n; i++) {
    const a = p(i, -.05, dick), b = p(i + 1, -.05, dick), c = p(i + 1, bis, dick * .6), d = p(i, bis, dick * .6);
    t.push([[a, d, c], 1], [[a, c, b], 1]);
  }
  return t;
}

function laubkrone(stufe, unten, mitStamm) {
  const roh = new THREE.IcosahedronGeometry(1, stufe).attributes.position, t = [];
  const forme = i => {
    const x = roh.getX(i), y = roh.getY(i), z = roh.getZ(i);
    const d = .95 + .07 * Math.sin(x * 5 + z * 3) * Math.cos(y * 4);
    // Oben rund, unten flacher auslaufend
    return [x * d * 1.03, unten + (1 - unten) * (y * d * .5 + .5), z * d * 1.03];
  };
  for (let i = 0; i < roh.count; i += 3) t.push([[forme(i), forme(i + 1), forme(i + 2)], 0]);
  return netz(mitStamm ? [...t, ...stamm(.07, .5)] : t);
}

function nadelkrone(etagen, ecken, mitStamm) {
  const t = [];
  for (let e = 0; e < etagen; e++) {
    const q = e / etagen, spitze = 1 - q * .8, rand = Math.max(.07, 1 - (e + 1.35) / etagen * .86), r = .22 + .78 * (e + 1) / etagen;
    const zacke = i => {
      const w = (i / ecken + e * .13) * 6.2832, innen = i % 2 && ecken > 8;
      const s = r * (innen ? .68 : 1) * (.9 + .1 * Math.sin(i * 5.1 + e * 3.3));
      return [Math.cos(w) * s, rand + (innen ? .025 : -.01), Math.sin(w) * s];
    };
    for (let i = 0; i < ecken; i++) {
      const a = zacke(i), b = zacke((i + 1) % ecken);
      t.push([[[0, spitze, 0], b, a], 0]);
      if (ecken > 8) t.push([[[0, rand + .05, 0], a, b], 0]);
    }
  }
  return netz(mitStamm ? [...t, ...stamm(.055, .3)] : t);
}

// Laubbaum aus der Nähe: dunkler Kern und viele kleine Zweigflächen mit Blättern
function blattkrone(flaechen, unten) {
  const kern = laubkrone(1, .2, true), pos = [...kern.attributes.position.array], nor = [...kern.attributes.normal.array];
  const mer = [...kern.attributes.merkmal.array], idx = [...kern.index.array], uv = new Array(pos.length / 3 * 2).fill(0);
  for (let i = 0; i < pos.length / 3; i++) if (!mer[i * 3 + 1]) {
    pos[i * 3] *= .74; pos[i * 3 + 2] *= .74; pos[i * 3 + 1] = .58 + (pos[i * 3 + 1] - .58) * .74; mer[i * 3] *= .5;
  }
  const z = k => Math.abs(Math.sin(k * 127.1 + 311.7) * 43758.5453) % 1;
  const a = new THREE.Vector3(), t = new THREE.Vector3(), b = new THREE.Vector3(), n = new THREE.Vector3();
  for (let i = 0; i < flaechen; i++) {
    const y = 1 - 1.9 * (i + .5) / flaechen, q = Math.sqrt(1 - y * y), w = i * 2.39996 + z(i) * .5, tief = .74 + .2 * z(i + 50);
    n.set(Math.cos(w) * q, y, Math.sin(w) * q);
    a.set(z(i + 9) - .5, z(i + 19) - .5, z(i + 29) - .5).multiplyScalar(1.1).add(n).normalize();
    t.set(-Math.sin(w), z(i + 39) - .5, Math.cos(w)).cross(a).normalize();
    b.crossVectors(a, t);
    const g = (.40 + .16 * z(i + 70)) * Math.sqrt(90 / flaechen), start = pos.length / 3;
    for (const [u, v] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
      const x = n.x * tief + (t.x * u + b.x * v) * g, h = n.y * tief + (t.y * u + b.y * v) * g, zz = n.z * tief + (t.z * u + b.z * v) * g;
      pos.push(x, Math.max(.06, unten + (1 - unten) * (h * .5 + .5)), zz);
      nor.push(n.x, n.y * .8 + .25, n.z);
      mer.push(.62 + .42 * (n.y * .5 + .5) + .16 * z(i + 90), 0, 1);
      uv.push(u * .5 + .5, v * .5 + .5);
    }
    idx.push(start, start + 1, start + 2, start, start + 2, start + 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute('merkmal', new THREE.Float32BufferAttribute(mer, 3));
  g.setAttribute('blattuv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  return g;
}

function blattbild() {
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const x = c.getContext('2d'), z = k => Math.abs(Math.sin(k * 91.7) * 43758.5453) % 1;
  for (let i = 0; i < 190; i++) {
    const w = z(i) * 6.2832, d = Math.sqrt(z(i + 300)) * 108, hell = 120 + 135 * z(i + 600) * (.4 + .6 * i / 190);
    x.save();
    x.translate(128 + Math.cos(w) * d, 128 + Math.sin(w) * d); x.rotate(z(i + 900) * 6.2832);
    x.fillStyle = `rgb(${hell},${hell},${hell})`;
    x.beginPath(); x.moveTo(-15, 0); x.quadraticCurveTo(0, -11, 15, 0); x.quadraticCurveTo(0, 11, -15, 0); x.fill();
    x.restore();
  }
  const t = new THREE.CanvasTexture(c);
  t.anisotropy = 4;
  return t;
}

export function machBaeume(puffer, K, B, H, handy) {
  const n = puffer.byteLength / 12, u16 = new Uint16Array(puffer), u8 = new Uint8Array(puffer);
  const X = new Float32Array(n), Z = new Float32Array(n);
  const gruppe = new THREE.Group();
  const uFokus = { value: new THREE.Vector3(0, 0, 0) }; // x, z, Radius
  const R = handy ? 130 : 230, MAX = handy ? 1300 : 4200;

  const blatt = blattbild();
  const material = nah => {
    const einbau = (s, farbe) => {
      s.uniforms.uFokus = uFokus;
      s.vertexShader = s.vertexShader.replace('#include <common>', `#include <common>
          uniform vec3 uFokus; attribute vec3 merkmal; varying vec3 vMerkmal; varying vec3 vWelt;
          ${nah ? 'attribute vec2 blattuv; varying vec2 vBlatt;' : ''}`)
        .replace('#include <begin_vertex>', `#include <begin_vertex>
          vMerkmal = merkmal;
          ${nah ? 'vBlatt = blattuv;' : ''}
          vWelt = (instanceMatrix * vec4(position, 1.)).xyz;
          ${nah ? '' : 'if (distance(instanceMatrix[3].xz, uFokus.xy) < uFokus.z) transformed = vec3(0.);'}`);
      if (nah) {
        s.uniforms.uBlatt = { value: blatt };
        s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
          uniform sampler2D uBlatt; varying vec2 vBlatt; ${farbe ? '' : 'varying vec3 vMerkmal;'}`)
          .replace('#include <alphatest_fragment>', 'if (vMerkmal.z > .5 && texture2D(uBlatt, vBlatt).a < .35) discard;');
      }
      if (!farbe) return;
      s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
          varying vec3 vMerkmal; varying vec3 vWelt; ${RAUSCHEN}`)
        .replace('#include <color_fragment>', `#include <color_fragment>
          float rinde = step(.5, vMerkmal.y);
          ${nah ? `float weit = length(vViewPosition);
          float fein = rausch(vWelt * 4.2) * (1. - smoothstep(60., 160., weit));
          float laub = rausch(vWelt * 1.7) * .55 + fein * .45;
          // Kronenrand ausfransen, damit keine glatte Silhouette bleibt
          diffuseColor.rgb *= vMerkmal.z > .5 ? .68 + 1.0 * texture2D(uBlatt, vBlatt).r : 1.;
          float kante = vMerkmal.z > .5 ? 1. : abs(dot(normalize(vNormal), normalize(vViewPosition)));
          if (rinde < .5 && weit < 170. && kante < .42 * fein) discard;
          diffuseColor.rgb *= mix(.6 + .85 * laub, 1., rinde);` : `diffuseColor.rgb *= .78 + .45 * rausch(vWelt * .9);`}
          diffuseColor.rgb = mix(diffuseColor.rgb * vMerkmal.x, vec3(.13, .10, .075), rinde);`);
      if (nah) s.fragmentShader = s.fragmentShader.replace('#include <normal_fragment_begin>', `#include <normal_fragment_begin>
          if (vMerkmal.z > .5) normal = normalize(vNormal);
          else if (rinde < .5) normal = normalize(normal + (vec3(rausch(vWelt * 2.6), rausch(vWelt * 2.6 + 17.), rausch(vWelt * 2.6 + 41.)) - .5) * .9);`);
    };
    const m = new THREE.MeshLambertMaterial({ side: nah ? THREE.DoubleSide : THREE.FrontSide });
    m.onBeforeCompile = s => einbau(s, true);
    m.customProgramCacheKey = () => 'baum' + nah;
    const t = new THREE.MeshDepthMaterial({ side: THREE.DoubleSide });
    t.onBeforeCompile = s => einbau(s, false);
    t.customProgramCacheKey = () => 'baumtiefe' + nah;
    return [m, t];
  };
  const [fernMat, fernTiefe] = material(false), [nahMat, nahTiefe] = material(true);
  const formen = {
    fern: [laubkrone(handy ? 0 : 1, .1, false), nadelkrone(2, 6, false)],
    weit: [laubkrone(0, .1, false), nadelkrone(1, 5, false)],
    nah: [blattkrone(handy ? 60 : 120, .14), nadelkrone(handy ? 5 : 7, handy ? 10 : 14, true)],
  };

  const m4 = new THREE.Matrix4(), v = new THREE.Vector3(), c = new THREE.Color(), hsl = {};
  const setze = (im, k, i) => {
    const h = u16[i * 6 + 3] / 100, ra = u8[i * 12 + 8], r = Math.floor(ra / 2) * .06;
    const zufall = Math.abs(Math.sin(i * 12.9898) * 43758.5453) % 1;
    m4.makeRotationY(zufall * 6.2832).scale(v.set(r * (.93 + .14 * zufall), h, r * (1.07 - .14 * zufall)));
    m4.setPosition(X[i], u16[i * 6 + 2] * K.zskala, Z[i]);
    im.setMatrixAt(k, m4);
    // Luftbildfarbe, aber Schattenseiten aufhellen und Straßengrau vermeiden
    c.setRGB(u8[i * 12 + 9] / 255, u8[i * 12 + 10] / 255, u8[i * 12 + 11] / 255, THREE.SRGBColorSpace).getHSL(hsl, THREE.SRGBColorSpace);
    const nadel = ra & 1, l = (nadel ? .23 : .31) * .6 + hsl.l * .4 + (zufall - .5) * .05;
    const herbst = hsl.h < .13 || hsl.h > .9; // rotlaubige Bäume behalten ihre Farbe
    const ton = herbst && hsl.s > .16 ? hsl.h : THREE.MathUtils.clamp(hsl.h, .19, .36) * .5 + (nadel ? .33 : .25) * .5;
    c.setHSL(ton, THREE.MathUtils.clamp(hsl.s * 1.15, .2, .42), l, THREE.SRGBColorSpace);
    im.setColorAt(k, c);
  };

  const eimer = new Map(), ferne = [];
  for (let i = 0; i < n; i++) {
    X[i] = u16[i * 6] / 65535 * B; Z[i] = -u16[i * 6 + 1] / 65535 * H;
    const s = (X[i] / K.kachel | 0) + '_' + (-Z[i] / K.kachel | 0) + '_' + (u8[i * 12 + 8] & 1);
    if (!eimer.has(s)) eimer.set(s, []);
    eimer.get(s).push(i);
  }
  for (const [s, liste] of eimer) {
    const im = new THREE.InstancedMesh(formen.fern[+s.at(-1)], fernMat, liste.length);
    liste.forEach((i, k) => setze(im, k, i));
    im.customDepthMaterial = fernTiefe;
    im.castShadow = im.receiveShadow = true;
    im.computeBoundingSphere();
    im.userData.art = +s.at(-1);
    ferne.push(im);
    gruppe.add(im);
  }
  const nah = formen.nah.map(f => {
    const im = new THREE.InstancedMesh(f, nahMat, MAX);
    im.setColorAt(0, c);
    im.customDepthMaterial = nahTiefe;
    im.castShadow = im.receiveShadow = true;
    im.frustumCulled = false;
    im.count = 0;
    gruppe.add(im);
    return im;
  });

  const alt = new THREE.Vector2(1e9, 1e9), neu = new THREE.Vector2();
  // Detailkreis liegt vor der Kamera; bei weitem Blick wird er abgeschaltet.
  gruppe.userData.fokus = (kamera, ziel) => {
    for (const im of ferne) im.geometry = formen[kamera.position.distanceTo(im.boundingSphere.center) > (handy ? 600 : 1000) ? 'weit' : 'fern'][im.userData.art];
    const d = kamera.position.distanceTo(ziel);
    if (d > (handy ? 420 : 750)) {
      if (uFokus.value.z) { uFokus.value.z = 0; nah.forEach(m => { m.count = 0; }); alt.set(1e9, 1e9); }
      return;
    }
    neu.set(ziel.x - kamera.position.x, ziel.z - kamera.position.z);
    neu.multiplyScalar(Math.min(1, R * .6 / Math.max(1, neu.length()))).add(v.set(kamera.position.x, kamera.position.z, 0));
    if (d < R) neu.lerp(v.set(ziel.x, ziel.z, 0), .5);
    if (uFokus.value.z && neu.distanceTo(alt) < R * .15) return;
    alt.copy(neu);
    const wahl = [];
    for (let i = 0; i < n; i++) {
      const q = (X[i] - neu.x) ** 2 + (Z[i] - neu.y) ** 2;
      if (q < R * R) wahl.push([q, i]);
    }
    let r = R;
    if (wahl.length > MAX) { // im dichten Wald kleinerer Kreis statt zu vieler Dreiecke
      wahl.sort((a, b) => a[0] - b[0]);
      r = Math.sqrt(wahl[MAX][0]); wahl.length = MAX;
    }
    const zahl = [0, 0];
    for (const [, i] of wahl) { const a = u8[i * 12 + 8] & 1; setze(nah[a], zahl[a]++, i); }
    nah.forEach((m, a) => { m.count = zahl[a]; m.instanceMatrix.needsUpdate = m.instanceColor.needsUpdate = true; });
    uFokus.value.set(neu.x, neu.y, r);
  };
  return gruppe;
}
