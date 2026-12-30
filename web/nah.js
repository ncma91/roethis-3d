// Was erst aus der Nähe zählt: Himmel, Feinstruktur der Oberflächen und Gras.
import * as THREE from 'three';

const zufall = s => () => ((s = Math.imul(s ^ s >>> 15, 0x2c1b3c6d) + 0x9e3779b9 | 0) >>> 0) / 2 ** 32;

/** Kachelbares Rauschen: R feines Korn, G Halme, B weiche Flecken */
export function rauschbild(renderer) {
  const N = 256, z = zufall(7), roh = [0, 1, 2].map(() => Float32Array.from({ length: N * N }, z));
  const glatt = (a, rx, ry) => {
    for (const [r, sx, sy] of [[rx, 1, 0], [ry, 0, 1]]) {
      if (!r) continue;
      const b = new Float32Array(N * N);
      for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
        let s = 0;
        for (let k = -r; k <= r; k++) s += a[((y + k * sy + N) % N) * N + (x + k * sx + N) % N];
        b[y * N + x] = s / (2 * r + 1);
      }
      a = b;
    }
    let lo = 1, hi = 0, m = 0;
    for (const v of a) { m += v; lo = Math.min(lo, v); hi = Math.max(hi, v); }
    m /= a.length; const h = Math.max(hi - m, m - lo);
    return a.map(v => .5 + (v - m) / h * .5);
  };
  const [r, g, b] = [glatt(roh[0], 1, 1), glatt(roh[1], 1, 4), glatt(glatt(roh[2], 9, 9), 9, 9)];
  const d = new Uint8Array(N * N * 4);
  for (let i = 0; i < N * N; i++) d.set([r[i] * 255, g[i] * 255, b[i] * 255, 255], i * 4);
  const t = new THREE.DataTexture(d, N, N);
  Object.assign(t, { wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter,
    magFilter: THREE.LinearFilter, anisotropy: Math.min(4, renderer.capabilities.getMaxAnisotropy()), needsUpdate: true });
  return t;
}

/** Himmel mit Verlauf, Sonne und dünnen Wolken */
export function machHimmel(melde) {
  const u = { uSonne: { value: new THREE.Vector3(0, 1, 0) } };
  const m = new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, depthTest: false, fog: false, uniforms: u,
    vertexShader: 'varying vec3 r; void main() { r = position; vec4 p = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.); gl_Position = p.xyww; }',
    fragmentShader: `varying vec3 r; uniform vec3 uSonne;
      float h(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
      float n(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(h(i), h(i + vec2(1,0)), f.x), mix(h(i + vec2(0,1)), h(i + vec2(1,1)), f.x), f.y); }
      void main() {
        vec3 d = normalize(r); float t = clamp(d.y, 0., 1.);
        vec3 horizont = vec3(.503, .631, .745), c = mix(horizont, vec3(.105, .27, .56), pow(t, .55));
        vec2 p = d.xz / (d.y + .12) * 1.6; float w = 0., a = .5;
        for (int i = 0; i < 5; i++) { w += a * n(p); p = p * 2.03 + 7.1; a *= .5; }
        c = mix(c, vec3(.92, .94, .97), smoothstep(.50, .82, w) * smoothstep(.03, .25, d.y) * .75);
        float s = max(dot(d, normalize(uSonne)), 0.);
        c += vec3(1., .9, .7) * (pow(s, 900.) * 3. + pow(s, 24.) * .13);
        gl_FragColor = vec4(c, 1.);
        #include <colorspace_fragment>
      }` });
  const k = new THREE.Mesh(new THREE.SphereGeometry(1, 32, 16), m);
  k.frustumCulled = false; k.renderOrder = -10;
  melde(r => u.uSonne.value.copy(r));
  return k;
}

/** Grasbüschel rund um die Kamera, Farbe aus dem Luftbild; nur wo Kataster und Luftbild Grün zeigen */
export function machGras(bewuchs, { B, H, hoehe, handy, bild, kachel }) {
  const gruppe = new THREE.Group(), F = 10, WEIT = handy ? 26 : 44, DICHT = handy ? 8 : 14, breite = B / 2;
  const p = [], c = [], z = zufall(3);
  for (let i = 0; i < 6; i++) {
    const w = i * 1.047 + z(), l = .04 + z() * .08, b = .006 + z() * .005, hoch = .65 + z() * .35, x = Math.cos(w), y = Math.sin(w), neig = .10 + z() * .16;
    p.push(x * l - y * b, 0, y * l + x * b, x * l + y * b, 0, y * l - x * b, x * (l + neig), hoch, y * (l + neig));
    c.push(.5, .5, .5, .5, .5, .5, 1.25, 1.25, 1.1);
  }
  const geo = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(p, 3)).setAttribute('color', new THREE.Float32BufferAttribute(c, 3))
    .setAttribute('normal', new THREE.Float32BufferAttribute(p.map((_, i) => i % 3 === 1 ? 1 : 0), 3));
  const mat = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide });
  // Beidseitig gleich hell, wie der Boden darunter
  mat.onBeforeCompile = s => { s.fragmentShader = s.fragmentShader.replace('#include <normal_fragment_begin>', '#include <normal_fragment_begin>\nnormal = normalize(vNormal);'); };
  const farben = new Map(), leinwand = document.createElement('canvas');
  const farbeBei = (x, y) => {
    const s = x / kachel | 0, r = (H - y) / kachel | 0, id = r * 100 + s;
    let d = farben.get(id);
    if (!d) {
      const b = bild(r, s);
      if (!b) return null;
      leinwand.width = b.width; leinwand.height = b.height;
      const k = leinwand.getContext('2d', { willReadFrequently: true });
      k.drawImage(b, 0, 0);
      d = { b: b.width, d: k.getImageData(0, 0, b.width, b.height).data };
      if (farben.size > 5) farben.delete(farben.keys().next().value);
      farben.set(id, d);
    }
    const i = ((((H - y) / kachel - r) * d.b | 0) * d.b + ((x / kachel - s) * d.b | 0)) * 4;
    return [d.d[i], d.d[i + 1], d.d[i + 2]];
  };
  const felder = new Map(), m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), oben = new THREE.Vector3(0, 1, 0), farbe = new THREE.Color();
  const baue = (fx, fy) => {
    const zz = zufall(fx * 73856093 ^ fy * 19349663), liste = [];
    for (let i = 0; i < F * F * DICHT; i++) {
      const x = (fx + zz()) * F, y = (fy + zz()) * F, g = zz(), art = bewuchs[((H - y) / 2 | 0) * breite + (x / 2 | 0)];
      const dreh = zz();
      if (!art || x < 0 || y < 0 || x >= B || y >= H || (art === 3 && g > .45)) continue;
      const f = farbeBei(x, y);
      if (!f || 2 * f[1] - f[0] - f[2] < 6) continue;
      const h = (art === 1 ? .09 + g * .09 : art === 2 ? .18 + g * .30 : .2 + g * .35), breit = art === 1 ? 1.2 : 2;
      m4.compose(new THREE.Vector3(x, hoehe(x, y) - .01, -y), q.setFromAxisAngle(oben, dreh * 6.283), new THREE.Vector3(breit, h, breit));
      farbe.setRGB(f[0] / 255, f[1] / 255, f[2] / 255, THREE.SRGBColorSpace).multiplyScalar(1.05 + dreh * .5);
      liste.push([m4.clone(), farbe.clone()]);
    }
    if (!liste.length) return null;
    const im = new THREE.InstancedMesh(geo, mat, liste.length);
    liste.forEach(([a, b], i) => { im.setMatrixAt(i, a); im.setColorAt(i, b); });
    im.receiveShadow = true;
    im.computeBoundingSphere();
    return im;
  };
  gruppe.userData.blick = kamera => {
    const k = kamera.position, x = k.x, y = -k.z, ueber = k.y - hoehe(x, y), soll = new Set();
    if (ueber < WEIT) {
      const r = Math.sqrt(WEIT ** 2 - ueber ** 2), n = Math.ceil(r / F);
      const fx = Math.floor(x / F), fy = Math.floor(y / F);
      for (let i = -n; i <= n; i++) for (let j = -n; j <= n; j++)
        if (Math.hypot((fx + i + .5) * F - x, (fy + j + .5) * F - y) < r + F * .5) soll.add((fx + i) + ',' + (fy + j));
    }
    for (const [id, im] of felder) if (!soll.has(id)) { felder.delete(id); if (im) { gruppe.remove(im); im.dispose(); } }
    for (const id of soll) if (!felder.has(id)) {
      const im = baue(...id.split(',').map(Number));
      felder.set(id, im);
      if (im) gruppe.add(im);
    }
  };
  return gruppe;
}
