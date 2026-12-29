// Kirchtürme: Lage, Drehung und Höhen aus config.json, Bauform nach Fotos der Kirchen nachempfunden.
import * as THREE from 'three';
import { Bau } from './details.js?v=lokal';

const PUTZ = 0xf3f0e8, GESIMS = 0x8b8a80, HELM = 0x47504f, GOLD = 0xc9a03a, DUNKEL = 0x20272b;

function flaeche(bau, dreiecke, farbe) {
  const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(dreiecke.flat(2), 3));
  g.computeVertexNormals();
  bau.nimm(g, farbe);
}

// Teil vor jede der vier Wände setzen: bauTeil liefert eine Geometrie, deren Vorderseite nach +z zeigt
function vierSeiten(bau, mach, farbe, b, y, vor) {
  for (let i = 0; i < 4; i++) {
    const m = new THREE.Matrix4().makeRotationY(i * Math.PI / 2).multiply(new THREE.Matrix4().makeTranslation(0, y, b / 2 + vor));
    bau.nimm(mach(), farbe, m);
  }
}
function spitzbogen(breite, hoehe) {
  const s = new THREE.Shape(), h = breite / 2, k = hoehe - breite * .9;
  s.moveTo(-h, 0); s.lineTo(h, 0); s.lineTo(h, k);
  s.quadraticCurveTo(h, k + breite * .55, 0, hoehe); s.quadraticCurveTo(-h, k + breite * .55, -h, k); s.lineTo(-h, 0);
  return new THREE.ShapeGeometry(s, 6);
}

function giebelturm(t) {
  const b = new Bau(), B = t.breite, h = B / 2, T = t.traufe, G = t.giebel, S = t.spitze;
  const glocke = T - 5.6;
  b.kasten(B, T + 3, B, 0, -3, 0, PUTZ);
  b.kasten(B + .3, .28, B + .3, 0, glocke - .9, 0, GESIMS);
  // Giebeldreiecke
  for (let i = 0; i < 4; i++) {
    const m = new THREE.Matrix4().makeRotationY(i * Math.PI / 2);
    b.nimm(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([-h, T, h, h, T, h, 0, G, h], 3))
      .setAttribute('normal', new THREE.Float32BufferAttribute([0, 0, 1, 0, 0, 1, 0, 0, 1], 3)), PUTZ, m);
  }
  vierSeiten(b, () => spitzbogen(1.35, 4.5), GESIMS, B, glocke - .1, .03);
  vierSeiten(b, () => spitzbogen(1.05, 4.2), DUNKEL, B, glocke, .05);
  vierSeiten(b, () => new THREE.PlaneGeometry(.35, 1), DUNKEL, B, glocke - 4.2, .03);
  if (t.uhr) {
    vierSeiten(b, () => new THREE.CircleGeometry(.95, 28), 0xf7f4ec, B, T + 1.05, .06);
    vierSeiten(b, () => new THREE.RingGeometry(.78, .95, 28), 0x9c3b2a, B, T + 1.05, .07);
    vierSeiten(b, () => new THREE.CircleGeometry(.36, 20), 0xb4472f, B, T + 1.05, .08);
    vierSeiten(b, () => new THREE.PlaneGeometry(.07, .8).translate(0, .3, 0), GOLD, B, T + 1.05, .09);
    vierSeiten(b, () => new THREE.PlaneGeometry(.6, .08).translate(.22, 0, 0), GOLD, B, T + 1.05, .09);
  }
  // Helm: Kehlen laufen zu den Turmecken, Grate zu den Giebelspitzen; darüber schlanke Nadel
  const u = h + .38, ring = G + (S - G) * .07, r1 = B * .30, r2 = B * .27, spitze = [0, S, 0], tri = [];
  for (let i = 0; i < 4; i++) {
    const d = (x, z) => { const c = [[1, 0], [0, 1], [-1, 0], [0, -1]][i]; return [x * c[0] + z * c[1], -x * c[1] + z * c[0]]; };
    const p = (x, y, z) => { const [a, e] = d(x, z); return [a, y, e]; };
    const first = p(0, G + .25, u), eL = p(-u, T - .35, u), eR = p(u, T - .35, u);
    const oben = p(0, ring, r1), oL = p(-r2 * .72, ring, r2 * .72), oR = p(r2 * .72, ring, r2 * .72);
    tri.push([eL, first, oL], [first, oben, oL], [first, eR, oR], [first, oR, oben], [oL, oben, spitze], [oben, oR, spitze]);
  }
  flaeche(b, tri, HELM);
  for (let i = 0; i < 4; i++) {
    const m = new THREE.Matrix4().makeRotationY(i * Math.PI / 2).multiply(new THREE.Matrix4().makeTranslation(0, G + .75, u));
    b.nimm(new THREE.SphereGeometry(.16, 8, 6), GOLD, m);
  }
  b.nimm(new THREE.SphereGeometry(.28, 10, 8), GOLD, new THREE.Matrix4().makeTranslation(0, S + .1, 0));
  b.kasten(.09, 1.9, .09, 0, S + .3, 0, DUNKEL).kasten(.85, .09, .09, 0, S + 1.45, 0, DUNKEL);
  return b.fertig();
}

function zwiebelturm(t) {
  const b = new Bau(), B = t.breite, T = t.traufe, S = t.spitze, H = S - T;
  b.kasten(B, T - 1, B, 0, -3, 0, PUTZ);
  b.nimm(new THREE.CylinderGeometry(B * .53, B * .53, 4, 8).rotateY(Math.PI / 8), PUTZ, new THREE.Matrix4().makeTranslation(0, T - 2, 0));
  b.nimm(new THREE.CylinderGeometry(B * .6, B * .58, .35, 8).rotateY(Math.PI / 8), GESIMS, new THREE.Matrix4().makeTranslation(0, T, 0));
  vierSeiten(b, () => spitzbogen(1, 2.6), DUNKEL, B, T - 3.6, .06);
  const profil = [[.6, 0], [.66, .1], [.64, .2], [.52, .32], [.33, .44], [.2, .54], [.2, .6], [.27, .68], [.2, .78], [.08, .9], [0, 1]];
  b.nimm(new THREE.LatheGeometry(profil.map(([r, y]) => new THREE.Vector2(r * B, y * H)), 8), 0x6b7272, new THREE.Matrix4().makeTranslation(0, T + .15, 0));
  b.nimm(new THREE.SphereGeometry(.22, 8, 6), GOLD, new THREE.Matrix4().makeTranslation(0, S + .2, 0));
  b.kasten(.08, 1.6, .08, 0, S + .3, 0, DUNKEL).kasten(.7, .08, .08, 0, S + 1.25, 0, DUNKEL);
  return b.fertig();
}

export function machTuerme(liste) {
  const gruppe = new THREE.Group(), mat = new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide });
  for (const t of liste) {
    const m = new THREE.Mesh(t.helm === 'zwiebel' ? zwiebelturm(t) : giebelturm(t), mat);
    m.position.set(t.x, t.z, -t.y);
    m.rotation.y = t.winkel * Math.PI / 180;
    m.castShadow = m.receiveShadow = true;
    gruppe.add(m);
  }
  return gruppe;
}
